import time
from evidenceops.application.run_control import RunCancelled
from evidenceops.application.run_budget import RunBudgetExceeded

from evidenceops.application.model_protocol import ModelCallResult,ModelProvider,ModelProviderError,ModelRequest

class ModelGatewayError(RuntimeError):
	def __init__(self,error_code:str,error_message:str,error_detail_code:str|None=None)->None:
		super().__init__(error_message)
		self.error_code=error_code
		self.error_message=error_message
		self.error_detail_code=error_detail_code


class LLMGateway:
	def __init__(self,provider:ModelProvider,provider_name:str)->None:
		if not isinstance(provider_name,str) or not provider_name.strip():
			raise ValueError("provider_name不能为空")

		self._provider=provider
		self._provider_name=provider_name

	def complete(self,request:ModelRequest)->ModelCallResult:
		# 使用单调时钟测量耗时，避免系统时间调整导致负延迟。
		start_time=time.perf_counter()

		try:
			provider_response=self._provider.complete(request)
		except (RunCancelled,RunBudgetExceeded):
			# 控制流中断不属于供应商错误，交给Loop决定Run终止原因。
			raise
		except ModelProviderError as error:
			# 保留 Provider 的稳定错误分类，使编排层无需了解供应商协议。
			raise ModelGatewayError(error.error_code,error.error_message) from error
		except TimeoutError as error:
			raise ModelGatewayError("MODEL_TIMEOUT","模型请求超时") from error
		except ConnectionError as error:
			raise ModelGatewayError("MODEL_NETWORK_ERROR","模型网络请求失败") from error
		except Exception as error:
			raise ModelGatewayError("MODEL_EXECUTION_FAILED","模型调用失败",type(error).__name__) from error

		latency_ms=(time.perf_counter()-start_time)*1000

		return ModelCallResult(
			response=provider_response.response,
			provider=self._provider_name,
			model=provider_response.model,
			latency_ms=latency_ms,
			usage=provider_response.usage,
			request_id=request.request_id,
		)
