from typing import Any,TypedDict

from langgraph.graph import END,START,StateGraph

from evidenceops.application.agent_loop import AgentLoop,AgentLoopResult
from evidenceops.application.context_audit import ContextAudit
from evidenceops.application.model_protocol import FinalAnswer,ModelRequest,StructuredFinalAnswer,ToolCall,ToolCallBatch
from evidenceops.application.run_budget import RunBudget,RunBudgetExceeded
from evidenceops.application.run_control import RunCancelled,RunControl
from evidenceops.application.run_events import RunEvents
from evidenceops.application.token_budget import ContextBudgetError,TokenLedger
from evidenceops.application.llm_gateway import ModelGatewayError


class GraphState(TypedDict):
	session:dict[str,Any]
	phase:str


class LangGraphAgentLoop:
	"""用显式图节点执行单 Agent 循环，图状态仅存在于当前调用内。"""

	def __init__(self,agent_loop:AgentLoop)->None:
		self._agent_loop=agent_loop
		self._graph=self._build_graph()

	def _build_graph(self):
		builder=StateGraph(GraphState)
		builder.add_node("model_decision",self._model_decision)
		builder.add_node("tool_execution",self._tool_execution)
		builder.add_edge(START,"model_decision")
		builder.add_conditional_edges("model_decision",self._route_model,{
			"tool_execution":"tool_execution","finish":END,
		})
		builder.add_conditional_edges("tool_execution",self._route_tools,{
			"model_decision":"model_decision","finish":END,
		})
		return builder.compile()

	def run(self,prompt:str,run_id:str|None=None,events:RunEvents|None=None,budget:RunBudget|None=None,
		control:RunControl|None=None)->AgentLoopResult:
		prompt,run_id=self._agent_loop._validate(prompt,run_id)
		loop=self._agent_loop
		session={
			"prompt":prompt,"run_id":run_id,"events":events,"budget":budget,"control":control,
			"history":loop._build_history(prompt),"records":[],"context_audits":[],"tool_results":[],
			"ledger":TokenLedger(loop._context_config) if loop._context_config is not None else None,
			"model_round":0,"phase":"continue","final_answer":None,"error_code":None,
			"error_message":None,"context_budget_failure":None,"error_detail_code":None,
			"pending_calls":(),
		}
		# 不传入checkpointer，避免保存HTTP Client、Evidence正文或运行时依赖。
		state=self._graph.invoke({"session":session,"phase":"continue"})
		return self._result(state["session"])

	def _model_decision(self,state:GraphState)->dict:
		session=state["session"]
		loop=self._agent_loop
		session["model_round"]+=1
		try:
			if session["control"] is not None:
				session["control"].check()
			call_timeout=session["budget"].limit(loop._timeout_seconds) if session["budget"] is not None else loop._timeout_seconds
		except RunCancelled:
			self._fail(session,"RUN_CANCELLED","诊断已取消")
			return {"session":session,"phase":"finish"}
		except RunBudgetExceeded:
			self._fail(session,"RUN_TIMEOUT","诊断整体执行预算已耗尽")
			return {"session":session,"phase":"finish"}
		try:
			request,assembly=loop._start_model_round(session["history"],session["tool_results"],session["ledger"],
				session["run_id"],call_timeout,session["control"],session["budget"])
		except ContextBudgetError as error:
			session["context_budget_failure"]={"error_code":error.error_code,"message":str(error),**error.details}
			self._fail(session,error.error_code,str(error))
			return {"session":session,"phase":"finish"}
		if assembly is not None:
			session["context_audits"].append(ContextAudit(session["model_round"],request.request_id,assembly))
		started_at,started_clock=loop._model_started(request,session["model_round"],session["events"])
		call_result=None
		try:
			call_result=loop._gateway.complete(request)
			if session["control"] is not None:
				session["control"].check()
			if session["budget"] is not None:
				session["budget"].check()
		except RunCancelled:
			loop._record_model_round(session["records"],session["events"],request,session["model_round"],assembly,
				session["ledger"],call_result,started_at,started_clock,"RUN_CANCELLED")
			self._fail(session,"RUN_CANCELLED","诊断已取消")
			return {"session":session,"phase":"finish"}
		except RunBudgetExceeded:
			loop._record_model_round(session["records"],session["events"],request,session["model_round"],assembly,
				session["ledger"],call_result,started_at,started_clock,"RUN_TIMEOUT")
			self._fail(session,"RUN_TIMEOUT","诊断整体执行预算已耗尽")
			return {"session":session,"phase":"finish"}
		except ModelGatewayError as error:
			if session["budget"] is not None and session["budget"].remaining()<=0:
				code,message="RUN_TIMEOUT","诊断整体执行预算已耗尽"
			else:
				code,message=error.error_code,error.error_message
			loop._record_model_round(session["records"],session["events"],request,session["model_round"],assembly,
				session["ledger"],call_result,started_at,started_clock,code)
			self._fail(session,code,message)
			return {"session":session,"phase":"finish"}
		except Exception:
			loop._record_model_round(session["records"],session["events"],request,session["model_round"],assembly,
				session["ledger"],call_result,started_at,started_clock,"MODEL_EXECUTION_FAILED")
			self._fail(session,"MODEL_EXECUTION_FAILED","模型调用失败")
			return {"session":session,"phase":"finish"}
		loop._record_model_round(session["records"],session["events"],request,session["model_round"],assembly,
			session["ledger"],call_result,started_at,started_clock)
		response=call_result.response
		if call_result.usage is not None and call_result.usage.status=="invalid":
			self._fail(session,"TOKEN_USAGE_INVALID","模型返回的Token计量格式无效")
		elif isinstance(response,(FinalAnswer,StructuredFinalAnswer)):
			session["final_answer"]=response
			session["phase"]="finish"
		elif not isinstance(response,(ToolCall,ToolCallBatch)):
			self._fail(session,"INVALID_MODEL_RESPONSE","模型返回了无法识别的响应类型")
		else:
			calls=(response,) if isinstance(response,ToolCall) else response.calls
			seen_ids={result.tool_call_id for result in session["tool_results"]}
			if any(call.tool_call_id in seen_ids for call in calls):
				self._fail(session,"MODEL_PROTOCOL_ERROR","工具调用ID不能跨轮重复")
			else:
				session["pending_calls"]=calls
				session["phase"]="tools"
		return {"session":session,"phase":session["phase"]}

	def _tool_execution(self,state:GraphState)->dict:
		session=state["session"]
		loop=self._agent_loop
		try:
			results=loop._run_tools(session["pending_calls"],session["run_id"],session["model_round"],
				session["records"],session["events"],session["budget"],session["control"])
		except RunCancelled:
			self._fail(session,"RUN_CANCELLED","诊断已取消")
			return {"session":session,"phase":"finish"}
		except RunBudgetExceeded:
			self._fail(session,"RUN_TIMEOUT","诊断整体执行预算已耗尽")
			return {"session":session,"phase":"finish"}
		session["tool_results"].extend(results)
		session["history"]=loop._append_tool_history(session["history"],session["pending_calls"],results)
		failed=next((result for result in results if not result.ok),None)
		if failed is not None:
			self._fail(session,failed.error_code,failed.error_message,failed.error_detail_code)
		elif session["model_round"]>=loop._max_steps:
			self._fail(session,"AGENT_MAX_STEPS","Agent Loop达到最大执行步数")
		else:
			session["phase"]="continue"
		return {"session":session,"phase":session["phase"]}

	@staticmethod
	def _route_model(state:GraphState)->str:
		return "tool_execution" if state["phase"]=="tools" else "finish"

	@staticmethod
	def _route_tools(state:GraphState)->str:
		return "model_decision" if state["phase"]=="continue" else "finish"

	@staticmethod
	def _fail(session:dict[str,Any],code:str,message:str,detail_code:str|None=None)->None:
		session["error_code"]=code
		session["error_message"]=message
		session["error_detail_code"]=detail_code
		session["phase"]="finish"

	@staticmethod
	def _result(session:dict[str,Any])->AgentLoopResult:
		return AgentLoopResult(session["final_answer"],tuple(session["tool_results"]),session["error_code"],
			session["error_message"],tuple(session["records"]),tuple(session["context_audits"]),
			session["context_budget_failure"],session["error_detail_code"])
