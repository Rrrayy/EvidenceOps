import unittest
from contextlib import contextmanager
from dataclasses import replace

from evidenceops.domain.diagnosis_report import DiagnosisClaim
from evidenceops.evaluation.__main__ import PROJECT_ROOT,case_service,verify_fixtures
from evidenceops.evaluation.core import aggregate_metrics,calculate_cost,check_execution,evaluation_metrics,load_cases,match_calls,match_dependencies,run_suite,summarize_usage


class EvaluationTests(unittest.TestCase):
	def test_one_to_one_calls_and_independent_order(self):
		calls=({"tool_name":"logs","arguments":{"service":"a"}},
			{"tool_name":"metrics","arguments":{"service":"a"}})
		self.assertTrue(match_calls(calls,tuple(reversed(calls))))
		self.assertFalse(match_calls(calls,calls+(calls[0],)))
		self.assertFalse(match_calls((calls[0],calls[0]),(calls[0],)))
		self.assertFalse(match_calls(calls,(calls[0],{"tool_name":"metrics","arguments":{"service":"b"}})))

	def test_matching_handles_overlapping_expected_arguments(self):
		expected=({"tool_name":"logs","arguments":{}},{"tool_name":"logs","arguments":{"service":"a"}})
		actual=({"tool_name":"logs","arguments":{"service":"a"}},{"tool_name":"logs","arguments":{"service":"b"}})
		self.assertTrue(match_calls(expected,actual))

	def test_nested_parameter_types_are_compared(self):
		expected=({"tool_name":"logs","arguments":{"options":{"values":[1]}}},)
		actual=({"tool_name":"logs","arguments":{"options":{"values":[True]}}},)
		self.assertFalse(match_calls(expected,actual))
		self.assertTrue(match_calls(expected,expected))

	def test_invalid_pricing_fails_before_running_cases(self):
		def factory(case):
			self.fail("invalid pricing must be rejected before execution")
		for pricing in ([],{}, {"model":"x","currency":"CNY","version":"1","input_per_million":"-1","output_per_million":"1"}):
			with self.assertRaises(ValueError):
				run_suite((self.cases[0],),factory,"mock",pricing)

	def test_strict_arguments_reject_extra_parameters(self):
		expected=({"tool_name":"logs","arguments":{"service":"a"},"strict_arguments":True},)
		exact=({"tool_name":"logs","arguments":{"service":"a"}},)
		extra=({"tool_name":"logs","arguments":{"service":"a","limit":10}},)
		self.assertTrue(match_calls(expected,exact))
		self.assertFalse(match_calls(expected,extra))
		self.assertTrue(match_calls(({**expected[0],"strict_arguments":False},),extra))

	def test_strict_arguments_on_existing_case_rejects_extra_parameter(self):
		case=next(item for item in self.cases if item.case_id=="empty-log-keyword")
		call={**case.tool_calls[0],"strict_arguments":True}
		case=replace(case,tool_calls=(call,))
		with case_service(case,"mock") as service:
			result=service.execute("eval-strict-arguments",case.description)
			calls=service.observed_calls
		checks={item["name"]:item["passed"] for item in check_execution(case,result,calls)}
		self.assertTrue(checks["tool_calls_one_to_one"])
		changed=({**calls[0],"arguments":{**calls[0]["arguments"],"unexpected":True}},)
		checks={item["name"]:item["passed"] for item in check_execution(case,result,changed)}
		self.assertFalse(checks["tool_calls_one_to_one"])

	def test_knowledge_query_allows_rewrite_but_requires_core_terms_and_top_k(self):
		expected=({"tool_name":"search_knowledge","arguments":{"query":"Python找不到pandas","top_k":3},
			"query_contains":["ModuleNotFoundError","pandas","Python","pip"]},)
		rewritten=({"tool_name":"search_knowledge","arguments":{"query":"ModuleNotFoundError pandas 核对Python解释器和pip环境","top_k":3}},)
		self.assertTrue(match_calls(expected,rewritten))
		self.assertFalse(match_calls(expected,({**rewritten[0],"arguments":{"query":"ModuleNotFoundError pandas 核对Python解释器","top_k":3}},)))
		self.assertFalse(match_calls(expected,({**rewritten[0],"arguments":{"query":"ModuleNotFoundError pandas 核对Python解释器和pip环境","top_k":2}},)))
		self.assertFalse(match_calls(expected,rewritten+(rewritten[0],)))

	def test_knowledge_query_contract_is_loaded_from_case_file(self):
		cases=load_cases(PROJECT_ROOT/"samples"/"evaluation"/"knowledge_cases.json")
		self.assertEqual(cases[0].tool_calls[0]["query_contains"],["ModuleNotFoundError","pandas","Python","pip"])

	def test_retrieval_metrics_distinguish_unattempted_from_empty_results(self):
		case=replace(self.cases[0],required_chunk_ids=("chunk-required",),
			retrieval_expectations={"relevant_chunk_ids":["chunk-required"]})
		metrics=evaluation_metrics(case,self.execution,None)
		self.assertEqual(metrics["retrieval_status"],"not_attempted")
		self.assertIsNone(metrics["required_chunk_recall"])
		self.assertIsNone(metrics["relevant_chunk_recall"])
		self.assertIsNone(metrics["context_recall"])
		tool=next(item for item in self.execution.execution_records if item.kind=="tool")
		records=tuple(replace(item,tool_name="search_knowledge",query_arguments={"query":"query","top_k":3})
			if item is tool else item for item in self.execution.execution_records)
		searched=replace(self.execution,execution_records=records,evidences=())
		metrics=evaluation_metrics(case,searched,None)
		self.assertEqual(metrics["retrieval_status"],"complete")
		self.assertEqual(metrics["required_chunk_recall"],0)
		self.assertEqual(metrics["relevant_chunk_recall"],0)
		search_tool=next(item for item in records if item.kind=="tool")
		failed_records=tuple(replace(item,status="failed") if item is search_tool else item for item in records)
		failed=replace(self.execution,execution_records=failed_records,evidences=())
		metrics=evaluation_metrics(case,failed,None)
		self.assertEqual(metrics["retrieval_status"],"failed")
		self.assertIsNone(metrics["required_chunk_recall"])

	def test_wrong_terminal_status_and_tool_status_are_detected(self):
		from copy import copy
		from evidenceops.domain.diagnosis_run import RunStatus
		run=copy(self.execution.run)
		run._status=RunStatus.FAILED
		checks={item["name"]:item["passed"] for item in check_execution(self.cases[0],replace(self.execution,run=run))}
		self.assertFalse(checks["status"])
		first_tool=next(item for item in self.execution.execution_records if item.kind=="tool")
		records=tuple(replace(item,status="failed",error_code="TOOL_EXECUTION_FAILED") if item is first_tool else item
			for item in self.execution.execution_records)
		checks={item["name"]:item["passed"] for item in check_execution(self.cases[0],replace(self.execution,execution_records=records))}
		self.assertFalse(checks["tool_success"])

	def test_dependent_calls_require_an_earlier_model_round(self):
		expected=({"tool_name":"config","arguments":{}},
			{"tool_name":"database","arguments":{},"depends_on":[0]})
		first={"tool_name":"config","arguments":{},"model_round":1}
		second={"tool_name":"database","arguments":{},"model_round":2}
		self.assertTrue(match_dependencies(expected,(second,first)))
		self.assertFalse(match_dependencies(expected,(first,{**second,"model_round":1})))
		self.assertFalse(match_dependencies(expected,({**first,"model_round":3},second)))
		self.assertFalse(match_dependencies(expected,(first,{**second,"model_round":None})))

	def test_mock_executes_dependent_calls_in_separate_rounds(self):
		case=self.cases[0]
		calls=list(case.tool_calls)
		calls[1]={**calls[1],"depends_on":[0]}
		case=replace(case,tool_calls=tuple(calls))
		with case_service(case,"mock") as service:
			result=service.execute("eval-dependent",case.description)
			checks={item["name"]:item["passed"] for item in check_execution(case,result,service.observed_calls)}
		self.assertTrue(checks["tool_dependencies"])
		self.assertTrue(checks["tool_calls_one_to_one"])

	def test_dependency_matching_backtracks_for_identical_calls(self):
		expected=({"tool_name":"logs","arguments":{}},
			{"tool_name":"logs","arguments":{},"depends_on":[0]})
		actual=({"tool_name":"logs","arguments":{},"model_round":2},
			{"tool_name":"logs","arguments":{},"model_round":1})
		self.assertTrue(match_dependencies(expected,actual))

	def test_dependency_check_uses_execution_rounds(self):
		case=replace(self.cases[0],tool_calls=tuple(
			{**call,"depends_on":[0]} if index==1 else call
			for index,call in enumerate(self.cases[0].tool_calls)))
		records=tuple(replace(item,model_round=2) if item.tool_name==case.tool_calls[1]["tool_name"] else item
			for item in self.execution.execution_records)
		checks={item["name"]:item["passed"] for item in check_execution(case,replace(self.execution,execution_records=records))}
		self.assertTrue(checks["tool_dependencies"])
		checks={item["name"]:item["passed"] for item in check_execution(case,self.execution)}
		self.assertFalse(checks["tool_dependencies"])

	@classmethod
	def setUpClass(cls):
		cls.cases=load_cases(PROJECT_ROOT/"samples"/"evaluation"/"cases.json")
		with case_service(cls.cases[0],"mock") as service:
			cls.execution=service.execute("eval-test","评测器规则测试")

	def test_local_suite_and_case_isolation(self):
		report=run_suite(self.cases,lambda case:case_service(case,"mock"),"mock")
		self.assertEqual(len(self.cases),20)
		failures={item["case_id"]:[check["name"] for check in item["checks"] if not check["passed"]]
			for item in report["results"] if not item["rule_passed"]}
		self.assertEqual(failures,{})
		self.assertEqual(report["summary"]["rule_passed_count"],20)
		self.assertEqual(report["summary"]["semantic_review_pending"],14)
		self.assertEqual(report["summary"]["semantic_review_execution_only"],6)
		self.assertEqual(report["semantic_quality"]["report_eligible_cases"],14)
		self.assertEqual(len({item["response"]["run_id"] for item in report["results"]}),20)
		self.assertTrue(all(item["token_usage"]["unknown_calls"]>0 for item in report["results"]))
		reported=next(item for item in report["results"] if item["response"]["report"] is not None)
		last_model=next(record for record in reversed(reported["response"]["execution_records"]) if record["kind"]=="model")
		final_request=next(request for request in reported["model_requests"] if request["request_id"]==last_model["model_request_id"])
		citations=set(reported["response"]["report"]["root_cause"]["evidence_ids"])
		citations.update(identity for claim in reported["response"]["report"]["recommendations"] for identity in claim["evidence_ids"])
		self.assertTrue(citations<=set(final_request["visible_evidence_ids"]))
		self.assertTrue(citations<=set(final_request["visible_evidence_snapshots"]))
		self.assertTrue(final_request["request_payload_sha256"])

	def test_usage_aggregation_distinguishes_reported_and_unknown(self):
		model=next(item for item in self.execution.execution_records if item.kind=="model")
		complete=replace(model,usage_status="complete",reported_input_tokens=10,reported_output_tokens=4,reported_total_tokens=14,estimated_input_tokens=12)
		missing=replace(model,usage_status="missing",reported_input_tokens=None,reported_output_tokens=None,reported_total_tokens=None,estimated_input_tokens=20)
		usage=summarize_usage((complete,missing))
		self.assertEqual(usage["status"],"partial")
		self.assertEqual(usage["reported_total_tokens"],14)
		self.assertEqual(usage["estimated_input_tokens"],32)
		self.assertEqual(usage["unknown_calls"],1)
		self.assertIsNone(summarize_usage((missing,))["reported_total_tokens"])

	def test_context_estimator_calibration_reports_error_and_underestimation(self):
		metrics={"tool_precision":None,"tool_recall":None,"tool_f1":None,"extra_calls":0,
			"duplicate_call_ids":0,"dependency_order_valid":None,"tool_matched":0,"tool_expected":0,
			"reference_count":0,"valid_reference_count":0,"visible_reference_count":None,
			"retrieval_status":"not_attempted","required_chunk_recall":None,"relevant_chunk_recall":None,
			"context_recall":None,"token_estimates":[
				{"estimator_id":"heuristic-json-v1","absolute_error":12,"relative_error":0.2,"underestimated":True},
				{"estimator_id":"heuristic-json-v1","absolute_error":4,"relative_error":0.1,"underestimated":False}],
			"token_absolute_errors":[12,4],"token_relative_errors":[0.2,0.1]}
		report=aggregate_metrics([{"metrics":metrics,"wall_duration_ms":50}])
		self.assertEqual(report["token_estimator_ids"],["heuristic-json-v1"])
		self.assertEqual(report["token_estimate_sample_count"],2)
		self.assertEqual(report["mean_token_absolute_error"],8)
		self.assertEqual(report["p95_token_absolute_error"],12)
		self.assertAlmostEqual(report["mean_token_relative_error"],0.15)
		self.assertEqual(report["p95_token_relative_error"],0.2)
		self.assertEqual(report["token_underestimation_rate"],0.5)

	def test_cost_uses_configured_price_and_complete_reported_usage(self):
		model=next(item for item in self.execution.execution_records if item.kind=="model")
		model=replace(model,usage_status="complete",reported_input_tokens=1000,reported_output_tokens=500,reported_total_tokens=1500)
		pricing={"model":"test-model","currency":"CNY","version":"2026-11","input_per_million":"2","output_per_million":"4"}
		self.assertEqual(calculate_cost(summarize_usage((model,)),pricing)["amount"],"0.004")
		self.assertIsNone(calculate_cost(summarize_usage((replace(model,usage_status="missing"),)),pricing))
		with self.assertRaises(ValueError):
			calculate_cost(summarize_usage((model,)),{**pricing,"input_per_million":"-1"})

	def test_cancel_timeout_and_insufficient_run_checks(self):
		from evidenceops.domain.diagnosis_run import DiagnosisRun,RunStatus
		for status,error in ((RunStatus.CANCELLED,None),(RunStatus.FAILED,"RUN_TIMEOUT"),
			(RunStatus.FAILED,"EVIDENCE_INSUFFICIENT")):
			run=DiagnosisRun("run-eval-terminal","request-eval-terminal","diagnosis")
			run.transition(RunStatus.RUNNING)
			run.transition(status,error)
			case=replace(self.cases[0],expected_status=status.value,expected_error_code=error,
				tool_calls=(),required_sources=(),evidence_checks=(),expected_failure_stage="run")
			model=next(item for item in self.execution.execution_records if item.kind=="model")
			result=replace(self.execution,run=run,report=None,evidences=(),error_detail=None,
				execution_records=(replace(model,run_id=run.run_id),))
			checks=check_execution(case,result,())
			self.assertTrue(all(item["passed"] for item in checks),checks)

	def test_wrong_query_date_is_detected(self):
		records=tuple(replace(item,query_arguments={**item.query_arguments,"start_time":"2026-07-05T10:00:00+08:00"})
			if item.tool_name=="query_service_metrics" else item for item in self.execution.execution_records)
		checks=check_execution(self.cases[0],replace(self.execution,execution_records=records))
		self.assertFalse(next(item["passed"] for item in checks if item["name"]=="tool_parameters_1"))

	def test_extra_call_and_duplicate_id_are_detected(self):
		tool=next(item for item in self.execution.execution_records if item.kind=="tool")
		result=replace(self.execution,execution_records=self.execution.execution_records+(tool,))
		checks={item["name"]:item["passed"] for item in check_execution(self.cases[0],result)}
		self.assertFalse(checks["tool_call_count"])
		self.assertFalse(checks["tool_call_ids_unique"])
		self.assertFalse(checks["tool_calls_one_to_one"])

	def test_unknown_report_evidence_is_detected(self):
		report=replace(self.execution.report,root_cause=DiagnosisClaim("虚构证据",("unknown",)))
		checks=check_execution(self.cases[0],replace(self.execution,report=report))
		self.assertFalse(next(item["passed"] for item in checks if item["name"]=="report_references"))

	def test_required_chunk_must_be_retrieved_and_visible(self):
		from types import SimpleNamespace
		from evidenceops.domain.evidence import EvidenceSource
		evidence=replace(self.execution.evidences[0],source=EvidenceSource.KNOWLEDGE,source_metadata={"chunk_id":"chunk-required"})
		case=replace(self.cases[0],required_chunk_ids=("chunk-required",))
		model=next(item for item in reversed(self.execution.execution_records) if item.kind=="model" and item.status=="succeeded")
		audit=SimpleNamespace(model_round=model.model_round,model_request_id=model.model_request_id,assembly=SimpleNamespace(visible_evidence_ids=(evidence.evidence_id,),messages=()))
		result=replace(self.execution,evidences=(evidence,*self.execution.evidences[1:]),context_audits=(audit,))
		checks={item["name"]:item["passed"] for item in check_execution(case,result)}
		self.assertTrue(checks["required_chunks_retrieved"])
		self.assertTrue(checks["required_chunks_visible"])
		self.assertFalse(checks["report_references_visible"])
		audit.assembly.visible_evidence_ids=()
		checks={item["name"]:item["passed"] for item in check_execution(case,result)}
		self.assertTrue(checks["required_chunks_retrieved"])
		self.assertFalse(checks["required_chunks_visible"])

	def test_latest_failed_model_request_still_counts_as_context_visibility(self):
		from types import SimpleNamespace
		from evidenceops.domain.evidence import EvidenceSource
		evidence=replace(self.execution.evidences[0],source=EvidenceSource.KNOWLEDGE,source_metadata={"chunk_id":"chunk-required"})
		case=replace(self.cases[0],required_chunk_ids=("chunk-required",))
		model=next(item for item in reversed(self.execution.execution_records) if item.kind=="model")
		records=tuple(replace(item,status="failed",error_code="MODEL_TIMEOUT") if item is model else item
			for item in self.execution.execution_records)
		audit=SimpleNamespace(model_round=model.model_round,model_request_id=model.model_request_id,
			assembly=SimpleNamespace(visible_evidence_ids=(evidence.evidence_id,),messages=()))
		result=replace(self.execution,evidences=(evidence,*self.execution.evidences[1:]),
			execution_records=records,context_audits=(audit,))
		checks={item["name"]:item["passed"] for item in check_execution(case,result)}
		self.assertTrue(checks["required_chunks_visible"])
		checks={item["name"]:item["passed"] for item in check_execution(case,replace(result,context_audits=()))}
		self.assertFalse(checks["required_chunks_visible"])

	def test_cross_run_evidence_is_detected(self):
		evidences=(replace(self.execution.evidences[0],run_id="another-run"),*self.execution.evidences[1:])
		checks=check_execution(self.cases[0],replace(self.execution,evidences=evidences))
		self.assertFalse(next(item["passed"] for item in checks if item["name"]=="evidence_ownership"))

	def test_missing_execution_records_is_detected(self):
		checks=check_execution(self.cases[0],replace(self.execution,execution_records=()))
		self.assertFalse(next(item["passed"] for item in checks if item["name"]=="records_present"))

	def test_execution_error_counts_in_denominator_and_continues(self):
		# 执行异常也必须计入分母，不能通过跳过崩溃案例抬高成绩。
		@contextmanager
		def factory(case):
			if case.case_id==self.cases[0].case_id:
				raise RuntimeError("secret must not be printed")
			with case_service(case,"mock") as service:
				yield service
		report=run_suite(self.cases,factory,"mock")
		self.assertEqual(report["summary"]["execution_error_count"],1)
		self.assertEqual(report["summary"]["rule_pass_rate"],19/20)
		self.assertEqual(report["results"][0]["execution_error"],"RuntimeError")

	def test_fixture_mismatch_is_rejected(self):
		case=replace(self.cases[0],fixture_hashes={"samples/logs/order-service.jsonl":"0"*64})
		with self.assertRaises(ValueError):
			verify_fixtures(case)

	def test_empty_suite_is_rejected(self):
		with self.assertRaises(ValueError):
			run_suite((),None,"mock")

	def test_evidence_content_mismatch_is_detected(self):
		evidences=tuple(replace(item,summary="错误的匹配数量") for item in self.execution.evidences)
		checks=check_execution(self.cases[0],replace(self.execution,evidences=evidences))
		self.assertFalse(next(item["passed"] for item in checks if item["name"]=="evidence_content_0"))

	def test_empty_metric_failure_occurs_after_successful_tool(self):
		case=next(item for item in self.cases if item.case_id=="empty-metric-window")
		with case_service(case,"mock") as service:
			result=service.execute("eval-empty-metric",case.description)
		self.assertEqual(result.run.error_code,"EVIDENCE_COLLECTION_FAILED")
		self.assertEqual(result.error_detail["code"],"NO_METRIC_SAMPLES")
		self.assertIsNone(result.report)
		self.assertTrue(all(item.status=="succeeded" for item in result.execution_records if item.kind=="tool"))
		self.assertTrue(all(item["passed"] for item in check_execution(case,result)))

	def test_mock_empty_logs_do_not_invent_timeouts(self):
		case=next(item for item in self.cases if item.case_id=="empty-log-window")
		with case_service(case,"mock") as service:
			result=service.execute("eval-empty-log",case.description)
		self.assertIn("日志匹配0条",result.report.root_cause.text)
		self.assertIn("不代表服务没有故障",result.report.root_cause.text)
		self.assertNotIn("线程池饱和同期出现",result.report.root_cause.text)

	def test_config_switch_returns_both_versions(self):
		case=next(item for item in self.cases if item.case_id=="config-switch-boundary")
		with case_service(case,"mock") as service:
			result=service.execute("eval-config-switch",case.description)
		self.assertEqual(len(result.evidences),2)
		self.assertIn("order-config-v1",result.evidences[0].summary)
		self.assertIn("order-config-v2",result.evidences[1].summary)

	def test_unrecorded_keyword_change_is_detected_by_eval_observer(self):
		case=next(item for item in self.cases if item.case_id=="empty-log-keyword")
		with case_service(case,"mock") as service:
			result=service.execute("eval-keyword",case.description)
			calls=service.observed_calls
		self.assertEqual(calls[0]["arguments"]["keywords"],["payment-service"])
		self.assertTrue(all(item["passed"] for item in check_execution(case,result,calls)))
		changed=({**calls[0],"arguments":{**calls[0]["arguments"],"keywords":["inventory-service"]}},)
		checks=check_execution(case,result,changed)
		self.assertFalse(next(item["passed"] for item in checks if item["name"]=="tool_parameters_0"))

	def test_observations_link_by_id_in_any_order(self):
		case=self.cases[0]
		with case_service(case,"mock") as service:
			result=service.execute("eval-observed-order",case.description)
			calls=service.observed_calls
		self.assertTrue(all(item["tool_call_id"] for item in calls))
		checks=check_execution(case,result,tuple(reversed(calls)))
		self.assertTrue(all(item["passed"] for item in checks))

	def test_repeated_tool_calls_keep_their_own_ids_and_arguments(self):
		original=next(item for item in self.cases if item.case_id=="empty-log-keyword")
		first=original.tool_calls[0]
		second={**first,"arguments":{**first["arguments"],"keywords":["inventory-service"]}}
		case=replace(original,tool_calls=(first,second))
		with case_service(case,"mock") as service:
			result=service.execute("eval-repeated-tools",case.description)
			calls=service.observed_calls
		self.assertEqual(len(calls),2)
		self.assertEqual(len({item["tool_call_id"] for item in calls}),2)
		self.assertEqual({tuple(item["arguments"]["keywords"]) for item in calls},
			{("payment-service",),("inventory-service",)})
		checks={item["name"]:item["passed"] for item in check_execution(case,result,tuple(reversed(calls)))}
		self.assertTrue(checks["tool_observations_linked"])
		self.assertTrue(checks["tool_calls_one_to_one"])

	def test_observation_id_and_tool_name_mismatches_fail(self):
		case=self.cases[0]
		with case_service(case,"mock") as service:
			result=service.execute("eval-observed-identity",case.description)
			calls=service.observed_calls
		variants=(
			({**calls[0],"tool_call_id":"unknown"},*calls[1:]),
			({**calls[0],"tool_call_id":calls[1]["tool_call_id"]},*calls[1:]),
			({**calls[0],"tool_name":"wrong-tool"},*calls[1:]),
			calls[1:],
		)
		for changed in variants:
			checks={item["name"]:item["passed"] for item in check_execution(case,result,changed)}
			self.assertFalse(checks["tool_observations_linked"])
			self.assertFalse(checks["tool_calls_one_to_one"])
