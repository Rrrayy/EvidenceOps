import json
from hashlib import sha256
from types import SimpleNamespace

import pytest

from evidenceops.application import knowledge_comparison as comparison


def test_database_snapshot_comparison_ignores_capture_time_and_detects_content_change():
	first={"captured_at":"2026-12-03T00:00:00+00:00","corpus_hash":"same"}
	second={"captured_at":"2026-12-03T00:01:00+00:00","corpus_hash":"same"}
	changed={"captured_at":"2026-12-03T00:01:00+00:00","corpus_hash":"changed"}
	assert comparison.database_snapshots_match(first,second)
	assert not comparison.database_snapshots_match(first,changed)


def test_cli_saves_audit_without_overwriting(tmp_path,monkeypatch,capsys):
	manifest=tmp_path/'manifest.json'
	cases=tmp_path/'cases.json'
	output=tmp_path/'result.json'
	manifest.write_text(json.dumps({'documents':[{'document_id':'manual','path':'manual.md','title':'Manual'}]}),encoding='utf-8')
	(manifest.parent/'manual.md').write_text('manual contents',encoding='utf-8')
	cases.write_text(json.dumps({'cases':[]}),encoding='utf-8')
	case_hash=sha256(cases.read_bytes()).hexdigest()
	disposed=[]
	engine=SimpleNamespace(dispose=lambda:disposed.append(True))
	monkeypatch.setattr(comparison.DatabaseSettings,'from_environment',lambda:None)
	monkeypatch.setattr(comparison,'create_database_engine',lambda settings:engine)
	monkeypatch.setattr(comparison,'create_session_factory',lambda engine:None)
	monkeypatch.setattr(comparison,'capture_database_snapshot',lambda *args:{'snapshot':'fixed'})
	monkeypatch.setattr(comparison,'configured_embedding_provider',lambda:None)
	def compare(*args):
		# 编码等待期间的文件修改不能改变本次实际使用的案例哈希。
		cases.write_text('changed',encoding='utf-8')
		return {'summary':{'bm25':{}},'bm25':{'k1':1.2},'results':[]}
	monkeypatch.setattr(comparison,'compare_cases',compare)
	monkeypatch.setattr('sys.argv',['comparison','--manifest',str(manifest),'--cases',str(cases),'--output',str(output)])
	comparison.main()
	saved=json.loads(output.read_text(encoding='utf-8'))
	assert saved['experiment']['cases_sha256']==case_hash
	assert saved['experiment']['started_at']<=saved['experiment']['finished_at']
	assert saved['summary']=={'bm25':{}} and saved['database_and_corpus']=={'snapshot':'fixed'} and disposed==[True]
	assert json.loads(capsys.readouterr().out)['output']==output.as_posix()
	with pytest.raises(ValueError,match='已存在'): comparison.main()
	assert json.loads(output.read_text(encoding='utf-8'))==saved
	assert disposed==[True]


def test_cli_disposes_engine_when_comparison_fails(tmp_path,monkeypatch):
	manifest=tmp_path/'manifest.json'
	cases=tmp_path/'cases.json'
	output=tmp_path/'result.json'
	manifest.write_text(json.dumps({'documents':[{'document_id':'manual','path':'manual.md','title':'Manual'}]}),encoding='utf-8')
	(manifest.parent/'manual.md').write_text('manual contents',encoding='utf-8')
	cases.write_text(json.dumps({'cases':[]}),encoding='utf-8')
	disposed=[]
	monkeypatch.setattr(comparison.DatabaseSettings,'from_environment',lambda:None)
	monkeypatch.setattr(comparison,'create_database_engine',lambda settings:SimpleNamespace(dispose=lambda:disposed.append(True)))
	monkeypatch.setattr(comparison,'create_session_factory',lambda engine:None)
	monkeypatch.setattr(comparison,'capture_database_snapshot',lambda *args:{'snapshot':'fixed'})
	monkeypatch.setattr(comparison,'configured_embedding_provider',lambda:None)
	def fail(*args): raise RuntimeError('provider failed')
	monkeypatch.setattr(comparison,'compare_cases',fail)
	monkeypatch.setattr('sys.argv',['comparison','--manifest',str(manifest),'--cases',str(cases),'--output',str(output)])
	with pytest.raises(RuntimeError,match='provider failed'): comparison.main()
	assert disposed==[True] and not output.exists()


def test_snapshot_only_writes_corpus_inventory_and_bm25_without_embedding(tmp_path,monkeypatch,capsys):
	manifest=tmp_path/'manifest.json'
	(root_cases:=tmp_path/'fragment_cases.json').write_text(json.dumps({'cases':[]}),encoding='utf-8')
	for filename in ('fragment_acceptance_cases.json','answerability_cases.json','acceptance_cases.json'):
		(tmp_path/filename).write_text(json.dumps({'cases':[]}),encoding='utf-8')
	manifest.write_text(json.dumps({'corpus_id':'local','documents':[{'document_id':'manual','path':'manual.md','title':'Manual'}]}),encoding='utf-8')
	(tmp_path/'manual.md').write_text('manual contents',encoding='utf-8')
	output=tmp_path/'inventory.json'
	disposed=[]
	engine=SimpleNamespace(dispose=lambda:disposed.append(True))
	monkeypatch.setattr(comparison.DatabaseSettings,'from_environment',lambda:None)
	monkeypatch.setattr(comparison,'create_database_engine',lambda settings:engine)
	monkeypatch.setattr(comparison,'create_session_factory',lambda engine:None)
	monkeypatch.setattr(comparison,'capture_database_snapshot',lambda *args:{'embedding_credentials_configured':False})
	monkeypatch.setattr(comparison,'hnsw_index_smoke',lambda *args:{'status':'completed','kind':'stored_vector_self_query_not_semantic_evaluation'})
	monkeypatch.setattr(comparison,'configured_embedding_provider',lambda:pytest.fail('inventory mode must not create an embedding provider'))
	monkeypatch.setattr(comparison,'compare_bm25_cases',lambda factory,document_ids,cases,top_k:{'case_count':len(cases),'summary':{}})
	monkeypatch.setattr('sys.argv',['comparison','--snapshot-only','--manifest',str(manifest),'--cases',str(root_cases),'--output',str(output)])
	comparison.main()
	saved=json.loads(output.read_text(encoding='utf-8'))
	assert saved['status']=='snapshot_and_bm25_complete_vector_modes_pending'
	assert set(saved['bm25'])=={'development_fragment','holdout_fragment','answerability_regression'}
	assert saved['database_and_corpus']['embedding_credentials_configured'] is False
	assert json.loads(capsys.readouterr().out)['status']==saved['status']
	assert disposed==[True]
