import json
from time import sleep

from evidenceops.application.agent_diagnosis_factory import build_agent_diagnosis_assembly
from evidenceops.application.model_protocol import StructuredFinalAnswer,ToolCall,ToolCallBatch
from evidenceops.application.agent_collection_result import AgentCollectionError
from evidenceops.application.token_budget import ContextConfig
from evidenceops.connectors.knowledge_search import build_knowledge_search_tool
from evidenceops.domain.diagnosis_run import DiagnosisRun
from evidenceops.infrastructure.providers.mock_provider import MockProvider
from evidenceops.mocks.thread_pool import build_thread_pool_tool


def build_final(evidence_id:str)->StructuredFinalAnswer:
	return StructuredFinalAnswer({
		"root_cause":{"text":"线程池当前存在积压","evidence_ids":[evidence_id]},
		"recommendations":[{"text":"检查线程池容量","evidence_ids":[evidence_id]}],
		"confidence":0.7,"limitations":"仅检查了线程池快照",
	})


def run_engine(execution_engine:str):
	run=DiagnosisRun("run-graph-parity","request-graph-parity","检查订单服务线程池")
	provider=MockProvider((ToolCall("call-pool","query_thread_pool_snapshot",{"service_name":"order-service"}),
		build_final("run-graph-parity-call-pool")))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(build_thread_pool_tool(),),"order-service",
		execution_engine=execution_engine)
	try:
		return assembly.evidence_collector.collect(run)
	finally:
		assembly.close()


def test_langgraph_matches_agent_loop_for_tool_evidence_and_report()->None:
	loop_result=run_engine("agent_loop")
	graph_result=run_engine("langgraph")

	assert graph_result.draft==loop_result.draft
	assert graph_result.evidences==loop_result.evidences
	assert [(item.kind,item.status,item.tool_name,item.tool_call_id) for item in graph_result.execution_records]==[
		(item.kind,item.status,item.tool_name,item.tool_call_id) for item in loop_result.execution_records]
	assert len(graph_result.context_audits)==len(loop_result.context_audits)


def test_langgraph_stops_after_maximum_model_rounds()->None:
	provider=MockProvider((ToolCall("call-pool","query_thread_pool_snapshot",{"service_name":"order-service"}),
		ToolCall("call-pool-again","query_thread_pool_snapshot",{"service_name":"order-service"})))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(build_thread_pool_tool(),),"order-service",
		max_steps=1,execution_engine="langgraph")
	try:
		result=assembly.evidence_collector._agent_loop.run("检查线程池",run_id="run-max-steps")
	finally:
		assembly.close()

	assert result.error_code=="AGENT_MAX_STEPS"
	assert len(result.tool_results)==1


def test_factory_rejects_unknown_execution_engine()->None:
	try:
		build_agent_diagnosis_assembly(MockProvider((build_final("unused"),)),"mock",(),"order-service",execution_engine="unknown")
	except ValueError as error:
		assert "execution_engine" in str(error)
	else:
		raise AssertionError("未知执行引擎应被拒绝")


def test_langgraph_preserves_tool_failure_code()->None:
	provider=MockProvider((ToolCall("call-unknown","missing_tool",{}),))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(build_thread_pool_tool(),),"order-service",
		execution_engine="langgraph")
	try:
		try:
			assembly.evidence_collector.collect(DiagnosisRun("run-tool-failure","request-tool-failure","查询不存在的工具"))
		except AgentCollectionError as error:
			assert error.error_code=="UNKNOWN_TOOL"
		else:
			raise AssertionError("图执行器必须保留ToolRuntime的失败码")
	finally:
		assembly.close()


def test_langgraph_skips_knowledge_after_observation_failure()->None:
	search_calls=[]
	tool=build_knowledge_search_tool(lambda query,**options:search_calls.append(query) or ())
	provider=MockProvider((ToolCallBatch((ToolCall("call-invalid","missing_tool",{}),
		ToolCall("call-knowledge","search_knowledge",{"query":"RPC timeout"}))),))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(tool,),"order-service",execution_engine="langgraph")
	try:
		try:
			assembly.evidence_collector.collect(DiagnosisRun("run-branch-failure","request-branch-failure","检查RPC超时"))
		except AgentCollectionError as error:
			assert error.error_code=="UNKNOWN_TOOL"
		else:
			raise AssertionError("现场工具失败后应终止当前执行批次")
	finally:
		assembly.close()

	assert search_calls==[]


def test_langgraph_uses_existing_run_terminal_and_event_contract()->None:
	events=[]
	def answer(request):
		tool_message=next(message for message in request.messages if message.get("role")=="tool")
		evidence_id=json.loads(tool_message["content"])["evidence_id"]
		return build_final(evidence_id)
	provider=MockProvider((ToolCall("call-pool","query_thread_pool_snapshot",{"service_name":"order-service"}),
		answer))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(build_thread_pool_tool(),),"order-service",
		execution_engine="langgraph")
	try:
		result=assembly.diagnosis_service.execute("request-graph-terminal","检查线程池",events.append)
	finally:
		assembly.close()

	assert result.run.status.value=="succeeded"
	assert result.report is not None
	assert result.model_config["prompt_contract"]["execution_engine"]=="langgraph"
	assert len(result.model_config["prompt_contract"]["tool_schema_sha256"])==64
	assert events[-1]["event"]=="run_completed"
	assert [item["sequence"] for item in events]==list(range(1,len(events)+1))


def test_langgraph_context_budget_failure_does_not_call_provider()->None:
	calls=[]
	provider=MockProvider((lambda request:calls.append(request),))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(),"order-service",execution_engine="langgraph",
		context_config=ContextConfig(context_window_tokens=30,max_output_tokens=10,safety_margin_tokens=5,max_run_tokens=100))
	try:
		result=assembly.diagnosis_service.execute("request-context-budget","这是一段足够长的中文故障描述，应该超过窗口")
	finally:
		assembly.close()

	assert result.run.status.value=="failed"
	assert result.run.error_code=="CONTEXT_BUDGET_EXCEEDED"
	assert calls==[]


def test_langgraph_rejects_report_reference_outside_current_evidence()->None:
	provider=MockProvider((ToolCall("call-pool","query_thread_pool_snapshot",{"service_name":"order-service"}),
		build_final("evidence-from-another-run")))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(build_thread_pool_tool(),),"order-service",
		execution_engine="langgraph")
	try:
		result=assembly.diagnosis_service.execute("request-invalid-report","检查线程池")
	finally:
		assembly.close()

	assert result.run.status.value=="failed"
	assert result.run.error_code=="INVALID_REPORT_EVIDENCE"
	assert result.report is None


def test_langgraph_cancellation_keeps_existing_run_terminal()->None:
	events=[]
	provider=MockProvider((lambda request:request.control.check() or build_final("unused"),))
	assembly=build_agent_diagnosis_assembly(provider,"mock",(),"order-service",execution_engine="langgraph")
	def sink(event):
		events.append(event)
		if event["event"]=="model_started":
			assembly.diagnosis_service.request_cancel(event["run_id"])
	try:
		result=assembly.diagnosis_service.execute("request-cancel-graph","测试取消",sink)
	finally:
		assembly.close()

	assert result.run.status.value=="cancelled"
	assert events[-1]["event"]=="run_cancelled"


def test_langgraph_run_timeout_keeps_existing_run_terminal()->None:
	def delayed_answer(request):
		sleep(0.03)
		return build_final("unused")
	assembly=build_agent_diagnosis_assembly(MockProvider((delayed_answer,)),"mock",(),"order-service",
		execution_engine="langgraph",run_timeout_seconds=0.01)
	try:
		result=assembly.diagnosis_service.execute("request-timeout-graph","测试整体超时")
	finally:
		assembly.close()

	assert result.run.status.value=="failed"
	assert result.run.error_code=="RUN_TIMEOUT"
