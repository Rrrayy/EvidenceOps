import json

from evidenceops.application.agent_diagnosis_factory import build_agent_diagnosis_assembly
from evidenceops.application.model_protocol import StructuredFinalAnswer,ToolCall
from evidenceops.application.agent_collection_result import AgentCollectionError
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
	assert events[-1]["event"]=="run_completed"
	assert [item["sequence"] for item in events]==list(range(1,len(events)+1))
