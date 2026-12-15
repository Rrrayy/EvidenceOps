"""固定小语料的片段级检索对照；不把无答案题计入正例平均值。"""
import argparse
import json
import math
import os
import statistics
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from sqlalchemy import func,select,text

from evidenceops.application.hybrid_knowledge import fuse_rankings,keyword_ranking
from evidenceops.application.bm25_knowledge import bm25_ranking
from evidenceops.application.knowledge_retrieval import KnowledgeMatch
from evidenceops.application.knowledge_corpus_cli import read_manifest
from evidenceops.application.vector_knowledge import VectorKnowledgeService
from evidenceops.domain.knowledge_vectors import EncodingConfig,validate_vectors
from evidenceops.infrastructure.database.knowledge_repository import SqlAlchemyKnowledgeRepository
from evidenceops.infrastructure.database.models import KnowledgeChunkSetRow,KnowledgeDocumentRow,KnowledgeEmbeddingSetRow,KnowledgeVectorRow,KnowledgeVersionRow
from evidenceops.infrastructure.database.session import DatabaseSettings,create_database_engine,create_session_factory
from evidenceops.infrastructure.knowledge_tools import configured_embedding_provider
from evidenceops.infrastructure.database.vector_repository import VectorRepository


def fragment_metrics(retrieved:tuple[str,...],relevant:frozenset[str],required:frozenset[str],top_k:int)->dict:
	if type(top_k) is not int or top_k<1: raise ValueError("top_k必须为正整数")
	if len(set(retrieved))!=len(retrieved) or len(retrieved)>top_k: raise ValueError("返回片段重复或超过top_k")
	if not required<=relevant: raise ValueError("必需片段必须属于相关片段")
	if not relevant:
		return {"precision_at_k":None,"recall_at_k":None,"reciprocal_rank":None,"ndcg_at_k":None,
			"required_hit":None,"returned_count":len(retrieved)}
	hits=len(set(retrieved)&relevant)
	first=next((rank for rank,identity in enumerate(retrieved,1) if identity in relevant),None)
	dcg=sum(1/math.log2(rank+1) for rank,identity in enumerate(retrieved,1) if identity in relevant)
	ideal_dcg=sum(1/math.log2(rank+1) for rank in range(1,min(top_k,len(relevant))+1))
	# 不足K仍以K作Precision分母；无答案题不能用召回为空冒充生成拒答。
	return {"precision_at_k":hits/top_k,"recall_at_k":hits/len(relevant),
		"reciprocal_rank":1/first if first else 0.0,"ndcg_at_k":dcg/ideal_dcg if ideal_dcg else None,
		"required_hit":required<=set(retrieved) if required else None,"returned_count":len(retrieved)}


def published_corpus_snapshot(factory,document_ids:tuple[str,...])->list[dict]:
	"""捕获发布指针、原文、切分与Embedding身份，用于发现评测期间的语料漂移。"""
	with factory() as session:
		repository=SqlAlchemyKnowledgeRepository(session)
		vector_repository=VectorRepository(session)
		snapshot=[]
		for document_id in sorted(document_ids):
			publication=vector_repository.active_publication(document_id)
			if publication is None: raise ValueError("评测语料包含未发布文档："+document_id)
			document=session.get(KnowledgeDocumentRow,document_id)
			chunk_set=session.get(KnowledgeChunkSetRow,publication.chunk_set_id)
			version=session.get(KnowledgeVersionRow,chunk_set.version_id) if chunk_set else None
			if document is None or version is None: raise ValueError("发布语料的文档版本不完整："+document_id)
			chunks=repository.load_chunks(document_id,publication.chunk_set_id)
			encoding=session.get(KnowledgeEmbeddingSetRow,publication.embedding_set_id) if publication.embedding_set_id else None
			vector_count=session.scalar(select(func.count()).select_from(KnowledgeVectorRow).where(
				KnowledgeVectorRow.embedding_set_id==publication.embedding_set_id)) if publication.embedding_set_id else 0
			snapshot.append({
				"document_id":document.document_id,"title":document.title,"source_ref":document.source_ref,
				"version_id":version.version_id,"source_content_hash":version.content_hash,
				"chunk_set_id":chunk_set.chunk_set_id,"splitter":{"algorithm_version":chunk_set.algorithm_version,
					"chunk_size":chunk_set.chunk_size,"chunk_overlap":chunk_set.chunk_overlap},
				"chunk_count":len(chunks),"chunks":[{"chunk_id":chunk.chunk_id,"content_hash":chunk.content_hash,
					"start_offset":chunk.start_offset,"end_offset":chunk.end_offset} for chunk in chunks],
				"embedding_set_id":publication.embedding_set_id,"embedding_status":encoding.status if encoding else None,
				"embedding_config":_embedding_config_snapshot(encoding) if encoding else None,
				"vector_count":vector_count,"authorization_status":"not_recorded",
			})
	return snapshot


def _embedding_config_snapshot(embedding_set:KnowledgeEmbeddingSetRow)->dict:
	config=EncodingConfig(**embedding_set.config)
	return {"provider":config.provider,"model":config.model,"revision":config.revision,"dimensions":config.dimensions,
		"fingerprint":embedding_set.config_fingerprint,"document_mode":config.document_mode,"query_mode":config.query_mode,
		"preprocessing":config.preprocessing,"truncation":config.truncation,"normalization":config.normalization,
		"document_prefix_sha256":sha256(config.document_prefix.encode("utf-8")).hexdigest(),
		"query_prefix_sha256":sha256(config.query_prefix.encode("utf-8")).hexdigest()}


def _query_vector_provider(config,vector):
	class CachedQueryVectorProvider:
		def __init__(self): self.config=config
		def encode(self,texts,purpose,budget):
			if purpose!="query" or len(texts)!=1: raise ValueError("评测只允许复用当前题的查询向量")
			return (vector,)
	return CachedQueryVectorProvider()


def _percentile(values:list[float],fraction:float)->float|None:
	if not values: return None
	ordered=sorted(values)
	return ordered[max(0,math.ceil(fraction*len(ordered))-1)]


def capture_database_snapshot(engine,factory,manifest_path:Path,dataset_paths:dict[str,Path])->dict:
	manifest=read_manifest(manifest_path)
	document_ids=tuple(item["document_id"] for item in manifest["documents"])
	corpus=published_corpus_snapshot(factory,document_ids)
	base=manifest_path.resolve().parent
	manifest_documents=[]
	for item in manifest["documents"]:
		source_path=(base/item["path"]).resolve()
		if not source_path.is_relative_to(base): raise ValueError("语料路径必须位于manifest目录")
		manifest_documents.append({"document_id":item["document_id"],"title":item["title"],"source_ref":item["path"],
			"file_sha256":sha256(source_path.read_bytes()).hexdigest(),"file_bytes":source_path.stat().st_size,
			"authorization_status":"not_recorded_in_manifest_or_database"})
	datasets=[]
	all_case_ids={}
	known_chunks={chunk["chunk_id"] for document in corpus for chunk in document["chunks"]}
	for role,path in dataset_paths.items():
		payload=json.loads(path.read_text(encoding="utf-8-sig"))
		cases=payload.get("cases") if isinstance(payload,dict) else None
		if not isinstance(cases,list): raise ValueError("评测题集必须包含cases数组："+role)
		case_ids=[case.get("case_id") for case in cases]
		if any(not isinstance(identity,str) or not identity.strip() for identity in case_ids) or len(set(case_ids))!=len(case_ids):
			raise ValueError("评测题集case_id为空或重复："+role)
		for identity in case_ids: all_case_ids.setdefault(identity,[]).append(role)
		labels={identity for case in cases for field in ("relevant_chunk_ids","required_chunk_ids") for identity in case.get(field,[])}
		datasets.append({"role":role,"path":path.as_posix(),"sha256":sha256(path.read_bytes()).hexdigest(),
			"case_count":len(cases),"case_ids":case_ids,"duplicate_case_ids_across_sets":[],
			"unknown_chunk_ids":sorted(labels-known_chunks),"description":payload.get("description")})
	for dataset in datasets:
		dataset["case_id_overlaps_with_other_sets"]=sorted(identity for identity in dataset["case_ids"]
			if len(all_case_ids[identity])>1)
	with engine.connect() as connection:
		if engine.dialect.name!="postgresql": raise ValueError("真实RAG基线要求PostgreSQL")
		database={"database_name":connection.execute(text("select current_database()")).scalar(),
			"postgresql_version":connection.execute(text("select version()")).scalar(),
			"pgvector_version":connection.execute(text("select extversion from pg_extension where extname='vector'")).scalar(),
			"alembic_revision":connection.execute(text("select version_num from alembic_version")).scalar(),
			"table_counts":{table:connection.execute(text("select count(*) from "+table)).scalar() for table in (
				"knowledge_documents","knowledge_versions","knowledge_chunk_sets","knowledge_chunks",
				"knowledge_embedding_sets","knowledge_chunk_vectors","knowledge_publications")},
			"hnsw_indexes":[dict(row) for row in connection.execute(text(
				"select c.relname as index_name,i.indisvalid as valid,pg_get_indexdef(i.indexrelid) as definition "
				"from pg_index i join pg_class c on c.oid=i.indexrelid "
				"join pg_class t on t.oid=i.indrelid where t.relname='knowledge_chunk_vectors' and "
				"pg_get_indexdef(i.indexrelid) ilike '%using hnsw%' order by c.relname")).mappings()]}
	return {"captured_at":datetime.now(timezone.utc).isoformat(),"database":database,
		"manifest":{"path":manifest_path.as_posix(),"sha256":sha256(manifest_path.read_bytes()).hexdigest(),
			"corpus_id":manifest.get("corpus_id"),"documents":manifest_documents},
		"published_corpus":corpus,"datasets":datasets,
		"dataset_role_policy":{"fragment_cases":"development set linked to the historical source Run",
			"fragment_acceptance_cases":"locally curated holdout; not an external blind test",
			"answerability_cases":"small answerability regression set, not a semantic quality score",
			"acceptance_cases":"legacy document-level regression reusing development case IDs"},
		"cross_dataset_case_id_overlaps":{identity:roles for identity,roles in sorted(all_case_ids.items()) if len(roles)>1},
		"embedding_credentials_configured":bool(os.getenv("EMBEDDING_API_KEY") or os.getenv("DASHSCOPE_API_KEY"))}


def database_snapshots_match(first:dict,second:dict)->bool:
	first_content={key:value for key,value in first.items() if key!="captured_at"}
	second_content={key:value for key,value in second.items() if key!="captured_at"}
	return first_content==second_content


def compare_bm25_cases(factory,document_ids,cases,top_k:int=3)->dict:
	service=VectorKnowledgeService(factory,max_candidates=50)
	started=perf_counter()
	results=[]
	latencies=[]
	for case in cases:
		case_started=perf_counter()
		matches=service.search_many(document_ids,case["query"],None,top_k=top_k,method="bm25")
		latency=perf_counter()-case_started
		latencies.append(latency)
		relevant=frozenset(case.get("relevant_chunk_ids",()))
		required=frozenset(case.get("required_chunk_ids",()))
		metrics=fragment_metrics(tuple(match.chunk.chunk_id for match in matches),relevant,required,top_k)
		results.append({"case_id":case["case_id"],"positive":bool(relevant),"query":case["query"],
			"metrics":metrics,"matches":[{"chunk_id":match.chunk.chunk_id,"document_id":match.document_id,
				"rank":match.rank,"score":match.score,"method":match.retrieval_method,
				"chunk_set_id":match.chunk.chunk_set.chunk_set_id,"content_hash":match.chunk.content_hash} for match in matches],
			"latency_seconds":latency})
	positive=[item for item in results if item["positive"]]
	negative=[item for item in results if not item["positive"]]
	return {"case_count":len(cases),"positive_case_count":len(positive),"negative_case_count":len(negative),
		"summary":{"precision_at_k":statistics.mean(item["metrics"]["precision_at_k"] for item in positive) if positive else None,
			"recall_at_k":statistics.mean(item["metrics"]["recall_at_k"] for item in positive) if positive else None,
			"mrr":statistics.mean(item["metrics"]["reciprocal_rank"] for item in positive) if positive else None,
			"ndcg_at_k":statistics.mean(item["metrics"]["ndcg_at_k"] for item in positive) if positive else None,
			"required_hits":sum(item["metrics"]["required_hit"] is True for item in positive),
			"required_cases":sum(item["metrics"]["required_hit"] is not None for item in positive),
			"negative_nonempty_cases":sum(item["metrics"]["returned_count"]>0 for item in negative),
			"latency_p50_seconds":statistics.median(latencies) if latencies else None,
			"latency_p95_seconds":_percentile(latencies,.95),"latency_total_seconds":perf_counter()-started},
		"results":results}


def hnsw_index_smoke(factory,document_ids:tuple[str,...],candidate_k:int=10)->dict:
	"""检查数据库HNSW路径；使用已存向量自查询，不把它当语义检索评测。"""
	with factory() as session:
		for document_id in sorted(document_ids):
			publication=VectorRepository(session).active_publication(document_id)
			if publication is None or publication.embedding_set_id is None: continue
			encoding=session.get(KnowledgeEmbeddingSetRow,publication.embedding_set_id)
			if encoding is None or encoding.status!="ready": continue
			vector_row=session.scalar(select(KnowledgeVectorRow).where(
				KnowledgeVectorRow.embedding_set_id==publication.embedding_set_id).order_by(KnowledgeVectorRow.chunk_id).limit(1))
			if vector_row is None: continue
			query_vector=validate_vectors((tuple(vector_row.vector),),1,vector_row.dimensions)[0]
			config=EncodingConfig(**encoding.config)
			query_chunk_id=vector_row.chunk_id
			query_embedding_set_id=publication.embedding_set_id
			break
		else:
			return {"status":"unavailable","reason":"manifest has no ready stored vectors"}
	cached_provider=_query_vector_provider(config,query_vector)
	query="synthetic stored-vector HNSW smoke test"
	started=perf_counter()
	exact=VectorKnowledgeService(factory,max_candidates=50,vector_search_mode="exact").search_many(
		document_ids,query,cached_provider,top_k=candidate_k)
	exact_seconds=perf_counter()-started
	started=perf_counter()
	hnsw=VectorKnowledgeService(factory,max_candidates=50,vector_search_mode="hnsw").search_many(
		document_ids,query,cached_provider,top_k=candidate_k)
	hnsw_seconds=perf_counter()-started
	exact_ids={match.chunk.chunk_id for match in exact}
	hnsw_ids={match.chunk.chunk_id for match in hnsw}
	return {"status":"completed","kind":"stored_vector_self_query_not_semantic_evaluation",
		"query_embedding_set_id":query_embedding_set_id,"query_chunk_id":query_chunk_id,
		"candidate_k":candidate_k,"exact_candidate_count":len(exact),"hnsw_candidate_count":len(hnsw),
		"exact_hnsw_candidate_recall":len(exact_ids&hnsw_ids)/len(exact_ids) if exact_ids else 1.0,
		"exact_search_seconds":exact_seconds,"hnsw_search_seconds":hnsw_seconds,
		"ef_search":40,"iterative_scan":"strict_order"}


def compare_cases(factory,document_ids,provider,cases,top_k=3,candidate_k=10)->dict:
	if type(top_k) is not int or not 1<=top_k<=50 or type(candidate_k) is not int or not top_k<=candidate_k<=50:
		raise ValueError("候选数与top_k无效")
	if not isinstance(cases,list) or not 1<=len(cases)<=100: raise ValueError("需要1到100个案例")
	seen=set()
	category_fields=("scenario","answerability","expected_disposition","incident_evidence_available","review_criteria")
	allowed_scenarios={"knowledge_answerable","incident_evidence_required","no_applicable_knowledge","applicability_mismatch","version_conflict"}
	allowed_dispositions={"answer_with_knowledge","insufficient_evidence","no_supported_knowledge_answer"}
	# 全部输入先校验，避免后面的坏案例使前面的付费请求白跑。
	for case in cases:
		if not isinstance(case,dict) or not isinstance(case.get("case_id"),str) or not case["case_id"].strip() or case["case_id"] in seen:
			raise ValueError("案例身份为空或重复")
		seen.add(case["case_id"])
		if not isinstance(case.get("query"),str) or not case["query"].strip(): raise ValueError("案例查询不能为空")
		for field in ("relevant_chunk_ids","required_chunk_ids"):
			labels=case.get(field)
			if not isinstance(labels,list) or any(not isinstance(identity,str) or not identity.strip() for identity in labels):
				raise ValueError("片段标注必须为非空身份列表")
			if len(set(labels))!=len(labels): raise ValueError("片段标注不能重复")
		relevant=frozenset(case["relevant_chunk_ids"])
		required=frozenset(case["required_chunk_ids"])
		if not required<=relevant: raise ValueError("必需片段必须属于相关片段")
		if any(field in case for field in category_fields):
			if case.get("scenario") not in allowed_scenarios: raise ValueError("answerability案例scenario无效")
			if case.get("answerability") not in ("answerable_from_knowledge","needs_incident_evidence","no_applicable_knowledge","not_represented_in_corpus"):
				raise ValueError("answerability标签无效")
			if case.get("expected_disposition") not in allowed_dispositions: raise ValueError("预期回答策略无效")
			facts=case.get("incident_evidence_available")
			criteria=case.get("review_criteria")
			if not isinstance(facts,list) or any(not isinstance(item,str) or not item.strip() for item in facts):
				raise ValueError("现场证据清单无效")
			if not isinstance(criteria,list) or not criteria or any(not isinstance(item,str) or not item.strip() for item in criteria):
				raise ValueError("人工审核标准无效")
			if case["scenario"]=="incident_evidence_required" and (case["answerability"]!="needs_incident_evidence" or case["expected_disposition"]!="insufficient_evidence"):
				raise ValueError("缺少现场证据案例必须预期证据不足")
			if case["scenario"] in ("version_conflict","applicability_mismatch") and case["answerability"]!="not_represented_in_corpus":
				raise ValueError("当前语料未建模的适用范围案例必须标记为不可评测")
	results=[]
	bind=factory.kw.get("bind")
	postgres=bind is not None and bind.dialect.name=="postgresql"
	# 此对照专用于当前受控小语料，超过50个候选直接失败，不截断假装完整。
	service=VectorKnowledgeService(factory,max_candidates=50,vector_search_mode="exact")
	hnsw_service=VectorKnowledgeService(factory,max_candidates=50,vector_search_mode="hnsw") if postgres else None
	published_snapshot=published_corpus_snapshot(factory,document_ids)
	chunk_snapshot=sorted((item["document_id"],item["chunk_set_id"],item["embedding_set_id"],chunk["chunk_id"],chunk["content_hash"])
		for item in published_snapshot for chunk in item["chunks"])
	evidence_snapshot=None
	query_embedding_seconds=[]
	exact_search_seconds=[]
	hnsw_search_seconds=[]
	for case in cases:
		relevant=frozenset(case["relevant_chunk_ids"])
		required=frozenset(case["required_chunk_ids"])
		config=provider.config
		started=perf_counter()
		query_text=config.prepare((case["query"],),"query")
		query_vector=validate_vectors(provider.encode(query_text,"query",30.0),1,config.dimensions)[0]
		embedding_seconds=perf_counter()-started
		query_embedding_seconds.append(embedding_seconds)
		cached_provider=_query_vector_provider(config,query_vector)
		started=perf_counter()
		ranked=service.search_many(document_ids,case["query"],cached_provider,top_k=50)
		exact_seconds=perf_counter()-started
		exact_search_seconds.append(exact_seconds)
		hnsw_ranked=()
		if hnsw_service is not None:
			started=perf_counter()
			hnsw_ranked=hnsw_service.search_many(document_ids,case["query"],cached_provider,top_k=50)
			hnsw_seconds=perf_counter()-started
			hnsw_search_seconds.append(hnsw_seconds)
		if published_corpus_snapshot(factory,document_ids)!=published_snapshot:
			raise ValueError("评测期间发布集合发生变化，请固定集合后重试")
		current=sorted((match.document_id,match.chunk.chunk_set.chunk_set_id,match.embedding_set_id,
			match.chunk.chunk_id,match.chunk.content_hash) for match in ranked)
		if current!=chunk_snapshot: raise ValueError("精确检索候选与发布快照不一致")
		current_evidence_snapshot=sorted((match.chunk.chunk_id,match.embedding_set_id,match.config_fingerprint,match.chunk.content_hash)
			for match in ranked)
		if evidence_snapshot is not None and current_evidence_snapshot!=evidence_snapshot:
			raise ValueError("评测期间检索身份发生变化")
		evidence_snapshot=current_evidence_snapshot
		if not relevant<={match.chunk.chunk_id for match in ranked}: raise ValueError("标注片段不属于当前发布集合，请重新审核版本")
		hnsw_exact_candidate_recall=None
		if hnsw_ranked:
			exact_candidates={match.chunk.chunk_id for match in ranked[:candidate_k]}
			hnsw_candidates={match.chunk.chunk_id for match in hnsw_ranked[:candidate_k]}
			hnsw_exact_candidate_recall=len(exact_candidates&hnsw_candidates)/len(exact_candidates) if exact_candidates else 1.0
		timings={"query_embedding_seconds":embedding_seconds,"exact_search_seconds":exact_seconds,
			"hnsw_search_seconds":hnsw_seconds if hnsw_ranked else None,
			"query_vector_bytes_estimate":config.dimensions*4,"exact_candidate_count":len(ranked),
			"hnsw_candidate_count":len(hnsw_ranked) if hnsw_ranked else None}
		stage_started=perf_counter()
		keyword=keyword_ranking(ranked,case["query"],candidate_k)
		timings["keyword_local_seconds"]=perf_counter()-stage_started
		stage_started=perf_counter()
		bm25=bm25_ranking(ranked,case["query"],candidate_k)
		timings["bm25_local_seconds"]=perf_counter()-stage_started
		stage_started=perf_counter()
		fused=fuse_rankings(ranked[:candidate_k],keyword,top_k)
		timings["keyword_rrf_local_seconds"]=perf_counter()-stage_started
		stage_started=perf_counter()
		bm25_fused=fuse_rankings(ranked[:candidate_k],bm25,top_k,keyword_name="bm25")
		timings["bm25_rrf_local_seconds"]=perf_counter()-stage_started
		hnsw_fused=fuse_rankings(hnsw_ranked[:candidate_k],bm25,top_k,keyword_name="bm25") if hnsw_ranked else ()
		result={"case_id":case["case_id"],"query":case["query"],"positive":bool(relevant),
			"relevant_chunk_ids":sorted(relevant),"required_chunk_ids":sorted(required),
			"shared_query_seconds":round(perf_counter()-started,4),"timings":timings,"modes":{},
			"hnsw_exact_candidate_recall_at_candidate_k":hnsw_exact_candidate_recall}
		for field in category_fields:
			if field in case: result[field]=case[field]
		modes=[("cosine",ranked[:top_k]),("keyword",keyword[:top_k]),("bm25",bm25[:top_k]),
			("hybrid",fused),("hybrid_bm25",bm25_fused)]
		if hnsw_ranked:
			modes.extend((("hnsw",hnsw_ranked[:top_k]),("hnsw_hybrid_bm25",hnsw_fused)))
		for name,matches in modes:
			result["modes"][name]={**fragment_metrics(tuple(match.chunk.chunk_id for match in matches),relevant,required,top_k),
				"required_ranks":{identity:next((rank for rank,match in enumerate(matches,1) if match.chunk.chunk_id==identity),None) for identity in sorted(required)},
				"matches":[{"chunk_id":match.chunk.chunk_id,"document_id":match.document_id,"score":match.score,
					"rank":match.rank,"method":match.retrieval_method,"embedding_set_id":match.embedding_set_id,
					"config_fingerprint":match.config_fingerprint,"chunk_set_id":match.chunk.chunk_set.chunk_set_id,
					"content_hash":match.chunk.content_hash,"retrieval_details":match.retrieval_details} for match in matches]}
		results.append(result)
	positive=[result for result in results if result["positive"]]
	summary={}
	mode_names=("cosine","keyword","bm25","hybrid","hybrid_bm25")+(("hnsw","hnsw_hybrid_bm25") if postgres else ())
	for name in mode_names:
		values=[result["modes"][name] for result in positive]
		critical=[value for value in values if value["required_hit"] is not None]
		summary[name]={key:sum(value[key] for value in values)/len(values) if values else None
			for key in ("precision_at_k","recall_at_k","reciprocal_rank")}
		summary[name].update(required_passes=sum(value["required_hit"] for value in critical),required_cases=len(critical))
		negative=[result["modes"][name] for result in results if not result["positive"]]
		summary[name].update(negative_nonempty_cases=sum(value["returned_count"]>0 for value in negative),negative_cases=len(negative))
	category_summary={}
	for scenario in sorted({case["scenario"] for case in cases if "scenario" in case}):
		group=[result for result in results if result.get("scenario")==scenario]
		category_summary[scenario]={"cases":len(group),"answerability_labels":sorted({case["answerability"] for case in group}),
			"expected_dispositions":sorted({case["expected_disposition"] for case in group}),"modes":{}}
		for name in mode_names:
			values=[case["modes"][name] for case in group]
			category_summary[scenario]["modes"][name]={
				"nonempty_cases":sum(value["returned_count"]>0 for value in values),
				"required_hits":sum(value["required_hit"] is True for value in values if value["required_hit"] is not None),
				"required_cases":sum(value["required_hit"] is not None for value in values),
			}
	return {"top_k":top_k,"candidate_k":candidate_k,"rrf_constant":60,"bm25":{"k1":1.2,"b":0.75,"tokenizer":"word-or-han-char-v1"},
		"positive_cases":len(positive),"negative_cases":len(results)-len(positive),"snapshot":evidence_snapshot,
		"published_corpus_snapshot":published_snapshot,"vector_search_modes":{"exact":True,"hnsw":postgres},
		"hnsw_config":{"m":16,"ef_construction":64,"ef_search":hnsw_service.hnsw_ef_search,
			"iterative_scan":"strict_order"} if hnsw_service else None,
		"summary":summary,"scenario_summary":category_summary,
		"latency_seconds":{"query_embedding_p50":statistics.median(query_embedding_seconds) if query_embedding_seconds else None,
			"query_embedding_p95":_percentile(query_embedding_seconds,.95),"exact_search_p50":statistics.median(exact_search_seconds) if exact_search_seconds else None,
			"exact_search_p95":_percentile(exact_search_seconds,.95),"hnsw_search_p50":statistics.median(hnsw_search_seconds) if hnsw_search_seconds else None,
			"hnsw_search_p95":_percentile(hnsw_search_seconds,.95)},
		"hnsw_exact_candidate_recall_at_candidate_k":statistics.mean(item["hnsw_exact_candidate_recall_at_candidate_k"]
			for item in results if item["hnsw_exact_candidate_recall_at_candidate_k"] is not None) if any(
			item["hnsw_exact_candidate_recall_at_candidate_k"] is not None for item in results) else None,
		"answerability_assessed":False,"results":results,
		"limitations":"片段标签需人工审核；检索指标不证明生成回答正确；知识资料不能单独证明本次故障根因；HNSW与exact使用同一查询向量和发布快照；当前Embedding Provider不回报Token usage，故费用未知；source authorization未记录在当前文档Schema；旧关键词为子串匹配，BM25为词项匹配，差异不只评分公式。"}


def main():
	parser=argparse.ArgumentParser(description="片段级cosine/BM25/RRF同题对照（最多50片段）")
	parser.add_argument("--manifest",type=Path,default=Path("samples/knowledge/manifest.json"))
	parser.add_argument("--cases",type=Path,default=Path("samples/knowledge/fragment_cases.json"))
	parser.add_argument("--case-role",choices=("development_fragment","holdout_fragment","answerability_regression"),default="development_fragment")
	parser.add_argument("--holdout-cases",type=Path,default=Path("samples/knowledge/fragment_acceptance_cases.json"))
	parser.add_argument("--answerability-cases",type=Path,default=Path("samples/knowledge/answerability_cases.json"))
	parser.add_argument("--document-cases",type=Path,default=Path("samples/knowledge/acceptance_cases.json"))
	parser.add_argument("--top-k",type=int,default=3)
	parser.add_argument("--candidate-k",type=int,default=10)
	parser.add_argument("--snapshot-only",action="store_true",help="不调用Embedding服务，只导出语料/数据库快照与BM25基线")
	parser.add_argument("--output",type=Path,help="保存完整审计JSON；拒绝覆盖已有结果")
	args=parser.parse_args()
	if args.output is not None and args.output.exists(): raise ValueError("输出文件已存在，请选择新的实验文件名")
	started_at=datetime.now(timezone.utc).isoformat()
	manifest=read_manifest(args.manifest)
	manifest_hash=sha256(args.manifest.read_bytes()).hexdigest()
	if args.cases.stat().st_size>100000: raise ValueError("案例文件过大")
	case_bytes=args.cases.read_bytes()
	cases=json.loads(case_bytes.decode("utf-8-sig"))["cases"]
	dataset_paths={
		"development_fragment":args.manifest.parent/"fragment_cases.json",
		"holdout_fragment":args.holdout_cases,
		"answerability_regression":args.answerability_cases,
		"document_level_acceptance":args.document_cases,
	}
	engine=create_database_engine(DatabaseSettings.from_environment())
	try:
		factory=create_session_factory(engine)
		document_ids=tuple(item["document_id"] for item in manifest["documents"])
		baseline_snapshot=capture_database_snapshot(engine,factory,args.manifest,dataset_paths)
		if args.snapshot_only:
			bm25_results={}
			for role in ("development_fragment","holdout_fragment","answerability_regression"):
				payload=json.loads(dataset_paths[role].read_text(encoding="utf-8-sig"))
				bm25_results[role]=compare_bm25_cases(factory,document_ids,payload["cases"],args.top_k)
			result={"schema_version":1,"status":"snapshot_and_bm25_complete_vector_modes_pending",
				"database_and_corpus":baseline_snapshot,"bm25":bm25_results,
				"hnsw_index_smoke":hnsw_index_smoke(factory,document_ids,max(args.top_k,args.candidate_k)),
				"vector_modes":{"exact":{"status":"pending","reason":"Embedding Provider credentials are not configured in this process"
					if not baseline_snapshot["embedding_credentials_configured"] else "snapshot-only was selected; run full comparison to measure"},
					"hnsw":{"status":"pending","reason":"Requires a query embedding to compare against exact"},
					"rrf":{"status":"pending","reason":"Hybrid fusion requires dense candidate results"}},
				"limitations":"BM25 reports retrieval against reviewed chunk labels only; it does not evaluate generated answers. Holdout labels are locally curated and not an external blind test. Source authorization is not represented in the current schema."}
		else:
			result=compare_cases(factory,document_ids,configured_embedding_provider(),cases,args.top_k,args.candidate_k)
			result["database_and_corpus"]=baseline_snapshot
			result["status"]="vector_baseline_complete"
			result["evaluation_set_role"]=args.case_role
			if not database_snapshots_match(baseline_snapshot,
				capture_database_snapshot(engine,factory,args.manifest,dataset_paths)):
				raise ValueError("Database or corpus changed during retrieval comparison")
		result["experiment"]={"started_at":started_at,"finished_at":datetime.now(timezone.utc).isoformat(),
			"cases_sha256":sha256(case_bytes).hexdigest(),"manifest_sha256":manifest_hash,
			"cases_file":args.cases.as_posix(),"case_role":args.case_role,"manifest_file":args.manifest.as_posix(),
			"runner_revision":__import__("subprocess").run(["git","rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()}
		if args.output is None:
			print(json.dumps(result,ensure_ascii=False,indent=2))
		else:
			# x模式防止并发覆盖；失败实验不会覆盖此前已完成的结果。
			with args.output.open("x",encoding="utf-8") as output:
				json.dump(result,output,ensure_ascii=False,indent=2)
			summary=result.get("summary")
			if summary is None:
				summary={role:report["summary"] for role,report in result.get("bm25",{}).items()}
			print(json.dumps({"output":args.output.as_posix(),"status":result.get("status"),
				"summary":summary},
				ensure_ascii=False,indent=2))
	finally: engine.dispose()


if __name__=="__main__": main()
