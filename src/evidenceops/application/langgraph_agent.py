from typing import TypedDict

from langgraph.graph import END,START,StateGraph

from evidenceops.application.agent_loop import AgentExecutionState,AgentLoop,AgentLoopResult
from evidenceops.application.run_budget import RunBudget
from evidenceops.application.run_control import RunControl
from evidenceops.application.run_events import RunEvents
from evidenceops.application.prompt_contract import PLANNING_INSTRUCTIONS
from evidenceops.application.tool_runtime import ToolResult


class GraphState(TypedDict):
	execution:AgentExecutionState
	prompt:str
	events:RunEvents|None
	budget:RunBudget|None
	control:RunControl|None
	observation_results:tuple[ToolResult,...]
	knowledge_results:tuple[ToolResult,...]


class LangGraphAgentLoop:
	"""将规划、受限工具子图、Evidence归并和报告生成编排为单Agent工作流。"""

	def __init__(self,execution:AgentLoop)->None:
		self._execution=execution
		self._observation_graph=self._build_worker_graph(self._observation_step)
		self._knowledge_graph=self._build_worker_graph(self._knowledge_step)
		self._graph=self._build_graph()

	@staticmethod
	def _build_worker_graph(step):
		builder=StateGraph(GraphState)
		builder.add_node("execute",step)
		builder.add_edge(START,"execute")
		builder.add_edge("execute",END)
		return builder.compile()

	def _build_graph(self):
		builder=StateGraph(GraphState)
		builder.add_node("tool_planning",self._tool_planning)
		builder.add_node("observation_subgraph",self._observation_graph)
		builder.add_node("knowledge_subgraph",self._knowledge_graph)
		builder.add_node("evidence_merge",self._evidence_merge)
		builder.add_node("report_generation",self._report_generation)
		builder.add_edge(START,"tool_planning")
		builder.add_conditional_edges("tool_planning",self._after_planning,{
			"execute":"observation_subgraph","finish":END,
		})
		builder.add_edge("observation_subgraph","knowledge_subgraph")
		builder.add_edge("knowledge_subgraph","evidence_merge")
		builder.add_conditional_edges("evidence_merge",self._after_merge,{
			"report":"report_generation","finish":END,
		})
		builder.add_edge("report_generation",END)
		return builder.compile()

	def run(self,prompt:str,run_id:str|None=None,events:RunEvents|None=None,budget:RunBudget|None=None,
		control:RunControl|None=None)->AgentLoopResult:
		state:GraphState={
			"execution":self._execution.new_execution_state(prompt,run_id,PLANNING_INSTRUCTIONS),
			"prompt":prompt,
			"events":events,
			"budget":budget,
			"control":control,
			"observation_results":(),
			"knowledge_results":(),
		}
		# 不启用Checkpoint，运行时对象和证据正文只在当前Run内存中流转。
		result=self._graph.invoke(state)
		return self._execution.execution_result(result["execution"])

	def _tool_planning(self,state:GraphState)->dict:
		self._execution.run_model_step(state["execution"],state["events"],state["budget"],state["control"],
			response_format_override="text")
		execution=state["execution"]
		if execution.phase=="complete":
			self._execution._fail(execution,"WORKFLOW_PLAN_MISSING_TOOLS","诊断规划阶段没有调用证据工具")
		return {"execution":execution}

	def _observation_step(self,state:GraphState)->dict:
		calls=tuple(call for call in state["execution"].pending_calls if call.tool_name!="search_knowledge")
		results=self._execution.execute_tool_calls(state["execution"],calls,state["events"],state["budget"],state["control"])
		failed=next((item for item in results if not item.ok),None)
		if failed is not None:
			self._execution._fail(state["execution"],failed.error_code,failed.error_message,failed.error_detail_code)
		return {"execution":state["execution"],"observation_results":results}

	def _knowledge_step(self,state:GraphState)->dict:
		if state["execution"].phase=="failed":
			return {"knowledge_results":()}
		calls=tuple(call for call in state["execution"].pending_calls if call.tool_name=="search_knowledge")
		results=self._execution.execute_tool_calls(state["execution"],calls,state["events"],state["budget"],state["control"])
		return {"execution":state["execution"],"knowledge_results":results}

	def _evidence_merge(self,state:GraphState)->dict:
		execution=state["execution"]
		results=state["observation_results"]+state["knowledge_results"]
		by_call_id={result.tool_call_id:result for result in results}
		merge_error=None
		if len(by_call_id)!=len(results) or set(by_call_id)-{call.tool_call_id for call in execution.pending_calls}:
			merge_error=("EVIDENCE_COLLECTION_FAILED","工具结果与规划调用不匹配")
		ordered_calls=tuple(call for call in execution.pending_calls if call.tool_call_id in by_call_id)
		ordered=tuple(by_call_id[call.tool_call_id] for call in ordered_calls)
		if len(ordered)!=len(execution.pending_calls):
			merge_error=merge_error or ("EVIDENCE_COLLECTION_FAILED","规划调用缺少对应工具结果")
		if any(result.tool_name!=call.tool_name for call,result in zip(ordered_calls,ordered)):
			merge_error=merge_error or ("EVIDENCE_COLLECTION_FAILED","工具结果名称与规划调用不匹配")
		evidence_ids=set()
		for result in ordered:
			for evidence in result.bound_evidences or ():
				if evidence.run_id!=execution.run_id or evidence.evidence_id in evidence_ids:
					merge_error=merge_error or ("EVIDENCE_COLLECTION_FAILED","Evidence身份或Run归属校验失败")
					break
				if (result.tool_name=="search_knowledge")!=(evidence.source.value=="knowledge"):
					merge_error=merge_error or ("EVIDENCE_COLLECTION_FAILED","Evidence来源与工具类别不匹配")
					break
				evidence_ids.add(evidence.evidence_id)
			if merge_error is not None:
				break
		prior_failure=(execution.error_code,execution.error_message,execution.error_detail_code) if execution.phase=="failed" else None
		execution.pending_calls=ordered_calls
		execution.pending_results=ordered
		self._execution.append_tool_results_step(execution)
		if prior_failure is not None:
			self._execution._fail(execution,*prior_failure)
		elif merge_error is not None:
			self._execution._fail(execution,*merge_error)
		return {"execution":execution}

	def _report_generation(self,state:GraphState)->dict:
		execution=state["execution"]
		if state["control"] is not None:
			state["control"].check()
		if state["budget"] is not None:
			state["budget"].check()
		self._execution.restore_report_history(execution,state["prompt"])
		self._execution.run_model_step(execution,state["events"],state["budget"],state["control"],
			tools_override=(),allow_tool_calls=False)
		return {"execution":execution}

	@staticmethod
	def _after_planning(state:GraphState)->str:
		return "execute" if state["execution"].phase=="tools" else "finish"

	@staticmethod
	def _after_merge(state:GraphState)->str:
		return "report" if state["execution"].phase=="model" else "finish"
