from typing import TypedDict

from langgraph.graph import END,START,StateGraph

from evidenceops.application.agent_loop import AgentExecutionState,AgentLoop,AgentLoopResult
from evidenceops.application.run_budget import RunBudget
from evidenceops.application.run_control import RunControl
from evidenceops.application.run_events import RunEvents


class GraphState(TypedDict):
	execution:AgentExecutionState
	events:RunEvents|None
	budget:RunBudget|None
	control:RunControl|None


class LangGraphAgentLoop:
	"""使用显式节点和类型化执行状态编排单 Agent 流程。"""

	def __init__(self,execution:AgentLoop)->None:
		self._execution=execution
		self._graph=self._build_graph()

	def _build_graph(self):
		builder=StateGraph(GraphState)
		builder.add_node("model_decision",self._model_decision)
		builder.add_node("tool_execution",self._tool_execution)
		builder.add_node("result_append",self._result_append)
		builder.add_edge(START,"model_decision")
		builder.add_conditional_edges("model_decision",self._after_model,{
			"tools":"tool_execution","finish":END,
		})
		builder.add_edge("tool_execution","result_append")
		builder.add_conditional_edges("result_append",self._after_results,{
			"model":"model_decision","finish":END,
		})
		return builder.compile()

	def run(self,prompt:str,run_id:str|None=None,events:RunEvents|None=None,budget:RunBudget|None=None,
		control:RunControl|None=None)->AgentLoopResult:
		state:GraphState={
			"execution":self._execution.new_execution_state(prompt,run_id),
			"events":events,"budget":budget,"control":control,
		}
		# Checkpoint 不启用，避免持久化运行时对象或诊断证据正文。
		result=self._graph.invoke(state)
		return self._execution.execution_result(result["execution"])

	def _model_decision(self,state:GraphState)->dict:
		self._execution.run_model_step(state["execution"],state["events"],state["budget"],state["control"])
		return {"execution":state["execution"]}

	def _tool_execution(self,state:GraphState)->dict:
		self._execution.run_tool_step(state["execution"],state["events"],state["budget"],state["control"])
		return {"execution":state["execution"]}

	def _result_append(self,state:GraphState)->dict:
		self._execution.append_tool_results_step(state["execution"])
		return {"execution":state["execution"]}

	@staticmethod
	def _after_model(state:GraphState)->str:
		return "tools" if state["execution"].phase=="tools" else "finish"

	@staticmethod
	def _after_results(state:GraphState)->str:
		return "model" if state["execution"].phase=="model" else "finish"
