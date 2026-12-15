from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from collections.abc import Callable
from dataclasses import dataclass,field,replace
from datetime import datetime,timezone
import logging
from threading import Lock
from time import perf_counter
from typing import Any
from evidenceops.domain.evidence import Evidence

from evidenceops.application.tool_errors import UnknownServiceError
from evidenceops.application.model_protocol import ToolCall,ToolCallBatch
from evidenceops.application.execution_record import ExecutionRecord
from evidenceops.application.run_events import RunEvents
from evidenceops.application.run_budget import RunBudget,RunBudgetExceeded
from evidenceops.application.run_control import RunCancelled,RunControl


TOOL_ERROR_MESSAGES={
	"RUN_CANCELLED":"诊断已取消",
	"RUN_TIMEOUT":"诊断整体执行预算已耗尽",
	"INVALID_ARGUMENTS":"工具参数无效",
	"UNKNOWN_SERVICE":"请求的数据源不可用",
	"TOOL_SOURCE_UNAVAILABLE":"只读数据源暂时不可用",
	"ACCESS_DENIED":"工具数据源拒绝访问",
	"TOOL_SOURCE_NOT_FOUND":"工具数据源未找到",
	"TOOL_TIMEOUT":"只读工具执行超时",
	"TOOL_EXECUTION_FAILED":"只读工具执行失败",
}


@dataclass(frozen=True,slots=True)
class ToolResult:
	tool_name:str
	ok:bool
	data:Any=None
	error_code:str|None=None
	error_message:str|None=None
	tool_call_id:str|None=None
	evidence_id:str|None=None
	execution_record:ExecutionRecord|None=None
	bound_evidences:tuple[Evidence,...]|None=None
	error_detail_code:str|None=None

	def __post_init__(self)->None:
		if not self.tool_name.strip():
			raise ValueError("tool_name不能为空")

		if self.tool_call_id is not None and (not isinstance(self.tool_call_id,str) or not self.tool_call_id.strip()):
			raise ValueError("tool_call_id不能为空")

		if self.evidence_id is not None and (not isinstance(self.evidence_id,str) or not self.evidence_id.strip()):
			raise ValueError("evidence_id不能为空")

		if self.ok and self.error_code is not None:
			raise ValueError("成功结果不能携带error_code")

		if self.ok and self.error_message is not None:
			raise ValueError("成功结果不能携带error_message")

		if not self.ok and not self.error_code:
			raise ValueError("失败结果必须携带error_code")

@dataclass(frozen=True,slots=True)
class ToolSpec:
	name:str
	read_only:bool
	validate_arguments:Callable[[dict[str,Any]],dict[str,Any]]
	handler:Callable[[dict[str,Any]],Any]
	parameters_schema:dict[str,Any]=field(default_factory=dict)
	controlled_handler:Callable[[dict[str,Any],RunControl],Any]|None=None
	timeout_seconds:float|None=None

	def __post_init__(self)->None:
		if not self.name.strip():
			raise ValueError("工具名称不能为空")

		if not callable(self.validate_arguments):
			raise TypeError("validate_arguments必须可调用")

		if not callable(self.handler):
			raise TypeError("handler必须可调用")

		if not isinstance(self.parameters_schema,dict):
			raise TypeError("parameters_schema必须是字典")
		if self.controlled_handler is not None and not callable(self.controlled_handler):
			raise TypeError("controlled_handler必须可调用")
		if self.timeout_seconds is not None:
			import math
			if not math.isfinite(self.timeout_seconds) or self.timeout_seconds<=0: raise ValueError("工具超时必须为有限正数")

	def to_model_schema(self)->dict[str,Any]:
		return {"type":"function","function":{"name":self.name,"parameters":self.parameters_schema,},}


class ToolRuntime:
	def __init__(self,tools:tuple[ToolSpec,...],timeout_seconds:float=1.0)->None:
		if timeout_seconds<=0:
			raise ValueError("timeout_seconds必须大于0")

		self._tools={tool.name:tool for tool in tools}
		self._timeout_seconds=timeout_seconds
		self._executor=ThreadPoolExecutor(max_workers=4)

	def execute(self,tool_name:str,arguments:dict[str,Any],tool_call_id:str|None=None,
		events:RunEvents|None=None,model_round:int|None=None,budget:RunBudget|None=None,
		control:RunControl|None=None)->ToolResult:
		started_at=datetime.now(timezone.utc)
		started_clock=perf_counter()
		if events is not None:
			events.emit("tool_started",model_round=model_round,tool_name=tool_name,tool_call_id=tool_call_id)
		# 仅记录已知只读查询的标量条件；不保存路径、密钥或任意工具负载。
		query_arguments=None
		if tool_name=="search_knowledge" and isinstance(arguments,dict):
			query_arguments={name:value for name,value in arguments.items() if name in ("query","top_k") and type(value) in (str,int)}
		if tool_name=="query_parsed_logs" and isinstance(arguments,dict):
			query_arguments={name:value for name,value in arguments.items() if name in ("source_id","limit") and type(value) in (str,int)}
		if tool_name in ("query_service_logs","query_service_metrics","query_service_config") and isinstance(arguments,dict):
			fields=("service_name","environment","start_time","end_time","at_time","error_type","limit")
			query_arguments={
				field:value for field,value in arguments.items()
				if field in fields and (value is None or isinstance(value,(str,int,float,bool)))
			}
		handler_times={}
		timing_lock=Lock()
		try:
			result=self._execute(tool_name,arguments,tool_call_id,handler_times,timing_lock,budget,control)
		except RunCancelled:
			result=ToolResult(tool_name,False,error_code="RUN_CANCELLED",error_message=self._safe_error_message("RUN_CANCELLED"),tool_call_id=tool_call_id)
		except RunBudgetExceeded:
			result=ToolResult(tool_name,False,error_code="RUN_TIMEOUT",error_message=self._safe_error_message("RUN_TIMEOUT"),tool_call_id=tool_call_id)
		except Exception as error:
			self._log_failure(tool_name,error)
			result=ToolResult(tool_name,False,error_code="TOOL_EXECUTION_FAILED",
				error_message=self._safe_error_message("TOOL_EXECUTION_FAILED"),tool_call_id=tool_call_id)
		finished_at=datetime.now(timezone.utc)
		with timing_lock:
			times=dict(handler_times)
		record=ExecutionRecord(
			kind="tool",started_at=started_at,finished_at=finished_at,
			duration_ms=(perf_counter()-started_clock)*1000,
			status="succeeded" if result.ok else ("cancelled" if result.error_code=="RUN_CANCELLED" else "failed"),error_code=result.error_code,
			tool_name=tool_name,tool_call_id=tool_call_id,
			handler_started_at=times.get("started_at"),handler_finished_at=times.get("finished_at"),
			query_arguments=query_arguments,
		)
		if events is not None:
			events.emit("tool_finished",model_round=model_round,tool_name=tool_name,tool_call_id=tool_call_id,
				status=record.status,error_code=record.error_code,duration_ms=record.duration_ms,
				handler_started_at=record.handler_started_at.isoformat() if record.handler_started_at else None,
				handler_finished_at=record.handler_finished_at.isoformat() if record.handler_finished_at else None)
		return replace(result,execution_record=record)

	def _execute(
		self,
		tool_name:str,
		arguments:dict[str,Any],
		tool_call_id:str|None=None,
		handler_times:dict|None=None,
		timing_lock:Any=None,
		budget:RunBudget|None=None,
		control:RunControl|None=None,
	)->ToolResult:
		if control is not None:
			control.check()
		if budget is not None:
			budget.check()
		tool=self._tools.get(tool_name)

		if tool is None:
			return ToolResult(
				tool_name,
				False,
				error_code="UNKNOWN_TOOL",
				error_message="工具不存在",
				tool_call_id=tool_call_id,
			)

		if not isinstance(arguments,dict):
			return ToolResult(
				tool_name,
				False,
				error_code="INVALID_ARGUMENTS",
				error_message="工具参数必须是JSON对象",
				tool_call_id=tool_call_id,
			)

		if not tool.read_only:
			return ToolResult(
				tool_name,
				False,
				error_code="TOOL_POLICY_DENIED",
				error_message="当前运行时只允许只读工具",
				tool_call_id=tool_call_id,
			)

		try:
			normalized_arguments=tool.validate_arguments(arguments)
		except (TypeError,ValueError) as error:
			return ToolResult(
				tool_name,
				False,
				error_code="INVALID_ARGUMENTS",
				error_message=self._safe_argument_message(arguments,error),
				tool_call_id=tool_call_id,
			)

		def invoke_handler():
			if control is not None:
				control.check()
			# 线程池排队也消耗预算，排队后才获得线程不能再启动过期任务。
			if budget is not None:
				budget.check()
			with timing_lock:
				handler_times["started_at"]=datetime.now(timezone.utc)
			try:
				return tool.controlled_handler(normalized_arguments,control) if (
					control is not None and tool.controlled_handler is not None) else tool.handler(normalized_arguments)
			finally:
				with timing_lock:
					handler_times["finished_at"]=datetime.now(timezone.utc)

		if budget is not None:
			budget.check()
		future=self._executor.submit(invoke_handler)
		timeout=tool.timeout_seconds if tool.timeout_seconds is not None else self._timeout_seconds

		try:
			if control is None:
				data=future.result(timeout=budget.limit(timeout) if budget is not None else timeout)
			else:
				# 短等待检查取消，不重置单次工具截止时间；运行线程仍由其handler负责清理。
				deadline=perf_counter()+(budget.limit(timeout) if budget is not None else timeout)
				while True:
					control.check()
					remaining=deadline-perf_counter()
					if remaining<=0:
						raise FutureTimeout()
					try:
						data=future.result(timeout=min(0.05,remaining))
						break
					except FutureTimeout:
						if future.done():
							raise
				control.check()
			if budget is not None:
				budget.check()
		except (RunCancelled,RunBudgetExceeded):
			future.cancel()
			raise
		except FutureTimeout as error:
			if future.done():
				# FutureTimeout与TimeoutError是同一类型，任务已完成表示异常来自handler。
				self._log_failure(tool_name,error)
				return ToolResult(
					tool_name,
					False,
					error_code="TOOL_TIMEOUT",
					error_message=self._safe_error_message("TOOL_TIMEOUT"),
					tool_call_id=tool_call_id,
				)
			# 只能取消尚未开始的任务，不能强杀已经运行的 handler 线程。
			future.cancel()

			return ToolResult(
				tool_name,
				False,
				error_code="RUN_TIMEOUT" if budget is not None and budget.remaining()<=0 else "TOOL_TIMEOUT",
				error_message="诊断整体执行预算已耗尽" if budget is not None and budget.remaining()<=0 else "工具执行超过时间限制",
				tool_call_id=tool_call_id,
			)
		except UnknownServiceError:
			return ToolResult(
				tool_name,
				False,
				error_code="UNKNOWN_SERVICE",
				error_message=self._safe_error_message("UNKNOWN_SERVICE"),
				tool_call_id=tool_call_id,
			)
		except ConnectionError:
			return ToolResult(
				tool_name,
				False,
				error_code="TOOL_SOURCE_UNAVAILABLE",
				error_message=self._safe_error_message("TOOL_SOURCE_UNAVAILABLE"),
				tool_call_id=tool_call_id,
			)
		except PermissionError:
			return ToolResult(
				tool_name,
				False,
				error_code="ACCESS_DENIED",
				error_message=self._safe_error_message("ACCESS_DENIED"),
				tool_call_id=tool_call_id,
			)
		except FileNotFoundError:
			return ToolResult(
				tool_name,
				False,
				error_code="TOOL_SOURCE_NOT_FOUND",
				error_message=self._safe_error_message("TOOL_SOURCE_NOT_FOUND"),
				tool_call_id=tool_call_id,
			)
		except Exception as error:
			self._log_failure(tool_name,error)
			return ToolResult(
				tool_name,
				False,
				error_code="TOOL_EXECUTION_FAILED",
				error_message=self._safe_handler_message(tool_name,error),
				tool_call_id=tool_call_id,
			)

		return ToolResult(tool_name,True,data=data,tool_call_id=tool_call_id)

	@staticmethod
	def _safe_error_message(error_code:str)->str:
		return TOOL_ERROR_MESSAGES.get(error_code,"工具执行失败")

	def _safe_argument_message(self,arguments:dict[str,Any],error:Exception)->str:
		message=str(error)
		for field in ("start_time","end_time","at_time"):
			if field in arguments and message.startswith(f"{field}时间格式无效"):
				return f"{field}时间格式无效"
		return self._safe_error_message("INVALID_ARGUMENTS")

	def _safe_handler_message(self,tool_name:str,error:Exception)->str:
		if tool_name=="query_service_config" and str(error)=="查询时刻存在多个生效配置版本，拒绝选择歧义结果":
			return "查询时刻存在多个生效配置版本，拒绝选择歧义结果"
		return self._safe_error_message("TOOL_EXECUTION_FAILED")

	def _log_failure(self,tool_name:str,error:Exception)->None:
		# 外部错误正文可能包含路径、凭据或上游响应，只记录异常类型。
		logging.getLogger(__name__).warning("Tool execution failed, tool_name=%s, exception_type=%s",
			tool_name,type(error).__name__)

	def execute_many(self,calls:tuple[ToolCall,...],events:RunEvents|None=None,model_round:int|None=None,
		budget:RunBudget|None=None,control:RunControl|None=None)->tuple[ToolResult,...]:
		ToolCallBatch(calls)
		# 调度线程与handler线程池分开，避免线程等待自身池内任务而死锁。
		with ThreadPoolExecutor(max_workers=4) as dispatcher:
			options={} if events is None else {"events":events,"model_round":model_round}
			if budget is not None:
				options["budget"]=budget
			if control is not None:
				options["control"]=control
			futures=[dispatcher.submit(self.execute,call.tool_name,call.arguments,call.tool_call_id,**options) for call in calls]
			# 按调用顺序汇总；任务在提交后已经并发运行。
			return tuple(future.result() for future in futures)

	def close(self)->None:
		self._executor.shutdown(wait=False,cancel_futures=True)
