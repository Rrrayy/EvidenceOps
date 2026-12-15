from evidenceops.application.prompt_contract import build_prompt_contract_snapshot
from evidenceops.evaluation.__main__ import source_snapshot


def test_prompt_contract_fingerprint_is_stable_and_tracks_tool_changes()->None:
	tools=({"type":"function","function":{"name":"query_logs","parameters":{"type":"object"}}},)
	first=build_prompt_contract_snapshot(tools,"json_object","langgraph")
	second=build_prompt_contract_snapshot(tools,"json_object","langgraph")
	changed=build_prompt_contract_snapshot(tools+({"type":"function","function":{"name":"search_knowledge"}},),
		"json_object","langgraph")

	assert first==second
	assert first["planning_prompt_version"]!="unused"
	assert first["report_schema_version"]=="diagnosis-report-schema-v1"
	assert len(first["prompt_template_sha256"])==64
	assert first["prompt_template_sha256"]==changed["prompt_template_sha256"]
	assert first["tool_schema_sha256"]!=changed["tool_schema_sha256"]
	assert "api_key" not in " ".join(first.keys()).lower()


def test_agent_loop_snapshot_marks_unused_planning_prompt()->None:
	snapshot=build_prompt_contract_snapshot((),"json_object","agent_loop")

	assert snapshot["planning_prompt_version"]=="unused"
	assert snapshot["planning_prompt_sha256"]=="unused"
	assert len(snapshot["report_prompt_sha256"])==64


def test_evaluation_source_snapshot_hashes_dirty_worktree_contents()->None:
	snapshot=source_snapshot()

	assert len(snapshot["source_tree_sha256"])==64
	assert snapshot["source_worktree_dirty"] in (True,False,None)
	assert snapshot["source_worktree_status_available"] is (snapshot["source_worktree_dirty"] is not None)
