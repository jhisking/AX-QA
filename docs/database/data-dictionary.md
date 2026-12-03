# 데이터 사전

`axqa/migrations/*.sql` 에서 자동 생성(tools/gen_docs.py). 주석은 마이그레이션 SQL 을 참고하세요.

## ai_dataset_cases

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| dataset_id | INTEGER | N |  |  |  |
| case_key | TEXT | N |  |  |  |
| input_json | TEXT | N |  |  |  |
| expected_output | TEXT | Y |  |  |  |
| reference_context | TEXT | Y |  |  |  |
| expected_sources_json | TEXT | N | '[]' |  |  |
| risk_level | TEXT | N | 'MEDIUM' |  |  |
| tags_json | TEXT | N | '[]' |  |  |
| pii_flag | INTEGER | N | 0 |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |

외래키: dataset_id → ai_datasets.id

## ai_datasets

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| name | TEXT | N |  |  |  |
| version | INTEGER | N | 1 |  |  |
| category | TEXT | N | 'LLM' |  | LLM, RAG, AGENT, SECURITY |
| stage | TEXT | N | 'DEV' |  | DEV, VALIDATION, PROD |
| description | TEXT | Y |  |  |  |
| approval_status | TEXT | N | 'DRAFT' |  | DRAFT, APPROVED, RETIRED |
| approved_by | INTEGER | Y |  |  |  |
| owner_id | INTEGER | Y |  |  |  |
| parent_dataset_id | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: parent_dataset_id → ai_datasets.id, owner_id → users.id, approved_by → users.id, project_id → projects.id

## ai_evaluation_results

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| evaluation_id | INTEGER | N |  |  |  |
| dataset_case_id | INTEGER | Y |  |  |  |
| case_key | TEXT | Y |  |  |  |
| input_text | TEXT | Y |  |  |  |
| actual_output | TEXT | Y |  |  |  |
| expected_output | TEXT | Y |  |  |  |
| metric_code | TEXT | N |  |  |  |
| score | REAL | Y |  |  |  |
| threshold | REAL | Y |  |  |  |
| passed | INTEGER | Y |  |  |  |
| reason | TEXT | Y |  |  |  |
| scoring_method | TEXT | Y |  |  | RULE, LLM_JUDGE, HUMAN |
| trace_ref | TEXT | Y |  |  |  |
| raw_result_ref | INTEGER | Y |  |  |  |

외래키: dataset_case_id → ai_dataset_cases.id, evaluation_id → ai_evaluations.id

## ai_evaluations

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| dataset_id | INTEGER | Y |  |  |  |
| dataset_version | INTEGER | Y |  |  |  |
| tool_integration_id | INTEGER | Y |  |  |  |
| job_id | INTEGER | Y |  |  |  |
| environment_id | INTEGER | Y |  |  |  |
| model_provider | TEXT | Y |  |  |  |
| model_name | TEXT | Y |  |  |  |
| model_version | TEXT | Y |  |  |  |
| prompt_version | TEXT | Y |  |  |  |
| evaluator | TEXT | Y |  |  | promptfoo, deepeval, phoenix, manual |
| evaluator_version | TEXT | Y |  |  |  |
| judge_model | TEXT | Y |  |  | LLM-as-a-Judge 모델명(사용 시) |
| status | TEXT | N |  |  |  |
| summary_json | TEXT | N | '{}' |  |  |
| raw_result_ref | INTEGER | Y |  |  |  |
| started_at | TEXT | Y |  |  |  |
| completed_at | TEXT | Y |  |  |  |
| created_by | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |

외래키: created_by → users.id, environment_id → environments.id, tool_integration_id → tool_integrations.id, dataset_id → ai_datasets.id, project_id → projects.id

## ai_suggestions

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| suggestion_type | TEXT | N |  |  | TEST_CASE_DRAFT, FAILURE_SUMMARY, DEFECT_ANALYSIS, REPORT_DRAFT |
| entity_type | TEXT | Y |  |  |  |
| entity_id | INTEGER | Y |  |  |  |
| status | TEXT | N | 'PROPOSED' |  | PROPOSED, ACCEPTED, REJECTED, ERROR |
| content_json | TEXT | N | '{}' |  |  |
| sources_json | TEXT | N | '[]' |  |  |
| provider | TEXT | Y |  |  |  |
| model_name | TEXT | Y |  |  |  |
| prompt_version | TEXT | Y |  |  |  |
| masked_items | INTEGER | N | 0 |  |  |
| input_sha256 | TEXT | Y |  |  |  |
| error_message | TEXT | Y |  |  |  |
| requested_by | INTEGER | Y |  |  |  |
| reviewed_by | INTEGER | Y |  |  |  |
| reviewed_at | TEXT | Y |  |  |  |
| created_at | TEXT | N |  |  |  |

외래키: reviewed_by → users.id, requested_by → users.id, project_id → projects.id

## audit_logs

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| actor_id | INTEGER | Y |  |  |  |
| actor_name | TEXT | Y |  |  |  |
| project_id | INTEGER | Y |  |  |  |
| action | TEXT | N |  |  |  |
| resource_type | TEXT | Y |  |  |  |
| resource_id | TEXT | Y |  |  |  |
| result | TEXT | N | 'SUCCESS' |  |  |
| detail_json | TEXT | N | '{}' |  |  |
| before_hash | TEXT | Y |  |  |  |
| after_hash | TEXT | Y |  |  |  |
| ip_address | TEXT | Y |  |  |  |
| correlation_id | TEXT | Y |  |  |  |
| prev_hash | TEXT | N |  |  |  |
| entry_hash | TEXT | N |  |  |  |
| created_at | TEXT | N |  |  |  |

## defect_history

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| defect_id | INTEGER | N |  |  |  |
| from_status | TEXT | Y |  |  |  |
| to_status | TEXT | Y |  |  |  |
| changes_json | TEXT | N | '{}' |  |  |
| note | TEXT | Y |  |  |  |
| actor_id | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |

외래키: actor_id → users.id, defect_id → defects.id

## defects

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| defect_key | TEXT | N |  |  |  |
| title | TEXT | N |  |  |  |
| description | TEXT | Y |  |  |  |
| reproduction_steps | TEXT | Y |  |  |  |
| severity | TEXT | N |  |  | CRITICAL, HIGH, MEDIUM, LOW |
| priority | TEXT | N | 'P2' |  | P1, P2, P3 |
| status | TEXT | N | 'OPEN' |  |  |
| environment_id | INTEGER | Y |  |  |  |
| version_found | TEXT | Y |  |  |  |
| assignee_id | INTEGER | Y |  |  |  |
| target_date | TEXT | Y |  |  |  |
| related_test_result_id | INTEGER | Y |  |  |  |
| related_requirement_id | INTEGER | Y |  |  |  |
| related_job_id | INTEGER | Y |  |  |  |
| related_finding_id | INTEGER | Y |  |  |  |
| root_cause | TEXT | Y |  |  |  |
| resolution | TEXT | Y |  |  |  |
| recurrence | INTEGER | N | 0 |  |  |
| created_by | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| closed_at | TEXT | Y |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: created_by → users.id, related_finding_id → findings.id, related_requirement_id → requirements.id, related_test_result_id → test_results.id, assignee_id → users.id, environment_id → environments.id, project_id → projects.id

## environments

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| name | TEXT | N |  |  |  |
| base_url | TEXT | Y |  |  |  |
| environment_type | TEXT | N |  |  | DEV, TEST, STAGING, PROD |
| status | TEXT | N | 'ACTIVE' |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: project_id → projects.id

## evidence

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| entity_type | TEXT | N |  |  | PROJECT, TEST_RUN, TEST_RESULT, DEFECT, JOB, AI_EVALUATION, REPORT |
| entity_id | INTEGER | Y |  |  |  |
| file_name | TEXT | N |  |  |  |
| storage_key | TEXT | N |  |  |  |
| mime_type | TEXT | Y |  |  |  |
| file_size | INTEGER | N |  |  |  |
| sha256 | TEXT | N |  |  |  |
| classification | TEXT | N | 'INTERNAL' |  | PUBLIC, INTERNAL, CONFIDENTIAL, SENSITIVE |
| is_raw | INTEGER | N | 0 |  | 1: 도구 원본 결과, 0: 가공/수동 |
| pii_detected | INTEGER | N | 0 |  |  |
| description | TEXT | Y |  |  |  |
| uploaded_by | INTEGER | Y |  |  |  |
| retention_until | TEXT | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: uploaded_by → users.id, project_id → projects.id

## findings

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| tool_integration_id | INTEGER | Y |  |  |  |
| tool_type | TEXT | N |  |  |  |
| category | TEXT | N |  |  | SECURITY, CODE, DATA |
| fingerprint | TEXT | N |  |  |  |
| rule_id | TEXT | Y |  |  |  |
| title | TEXT | N |  |  |  |
| severity | TEXT | N |  |  | CRITICAL, HIGH, MEDIUM, LOW, INFO |
| confidence | TEXT | Y |  |  |  |
| cwe | TEXT | Y |  |  |  |
| location | TEXT | Y |  |  | 민감정보 제거된 URL/파일 |
| evidence_text | TEXT | Y |  |  |  |
| solution | TEXT | Y |  |  |  |
| status | TEXT | N | 'OPEN' |  | OPEN, RESOLVED, ACCEPTED_RISK, FALSE_POSITIVE |
| first_seen_job_id | INTEGER | Y |  |  |  |
| last_seen_job_id | INTEGER | Y |  |  |  |
| first_seen_at | TEXT | N |  |  |  |
| last_seen_at | TEXT | N |  |  |  |
| resolved_at | TEXT | Y |  |  |  |

외래키: tool_integration_id → tool_integrations.id, project_id → projects.id

## jobs

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| job_type | TEXT | N |  |  | TOOL_RUN, TOOL_COLLECT, RESULT_IMPORT, REPORT, CONNECTION_TEST |
| tool_integration_id | INTEGER | Y |  |  |  |
| environment_id | INTEGER | Y |  |  |  |
| payload_json | TEXT | N | '{}' |  |  |
| result_json | TEXT | N | '{}' |  |  |
| status | TEXT | N |  |  |  |
| priority | INTEGER | N | 5 |  |  |
| idempotency_key | TEXT | Y |  |  |  |
| retry_count | INTEGER | N | 0 |  |  |
| max_retries | INTEGER | N | 0 |  |  |
| timeout_sec | INTEGER | N | 1800 |  |  |
| cancel_requested | INTEGER | N | 0 |  |  |
| scheduled_at | TEXT | Y |  |  |  |
| started_at | TEXT | Y |  |  |  |
| heartbeat_at | TEXT | Y |  |  |  |
| completed_at | TEXT | Y |  |  |  |
| error_message | TEXT | Y |  |  |  |
| log_evidence_id | INTEGER | Y |  |  |  |
| correlation_id | TEXT | N |  |  |  |
| created_by | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |

외래키: created_by → users.id, environment_id → environments.id, tool_integration_id → tool_integrations.id, project_id → projects.id

## measurements

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| metric_code | TEXT | N |  |  |  |
| value | REAL | N |  |  |  |
| numerator | REAL | Y |  |  |  |
| denominator | REAL | Y |  |  |  |
| unit | TEXT | Y |  |  |  |
| formula | TEXT | Y |  |  |  |
| tool_type | TEXT | Y |  |  |  |
| tool_version | TEXT | Y |  |  |  |
| tool_integration_id | INTEGER | Y |  |  |  |
| source_type | TEXT | N |  |  | TEST_RUN, AI_EVALUATION, JOB, PLATFORM |
| source_id | INTEGER | Y |  |  |  |
| group_key | TEXT | N |  |  | 집계 단위(도구 연계/스위트). 그룹별 최신값을 사용 |
| dataset_version | TEXT | Y |  |  |  |
| environment_id | INTEGER | Y |  |  |  |
| commit_sha | TEXT | Y |  |  |  |
| measured_at | TEXT | N |  |  |  |

외래키: environment_id → environments.id, tool_integration_id → tool_integrations.id, project_id → projects.id

## notifications

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| user_id | INTEGER | N |  |  |  |
| project_id | INTEGER | Y |  |  |  |
| event_type | TEXT | N |  |  |  |
| title | TEXT | N |  |  |  |
| body | TEXT | Y |  |  |  |
| link | TEXT | Y |  |  |  |
| dedup_key | TEXT | Y |  |  |  |
| read_at | TEXT | Y |  |  |  |
| created_at | TEXT | N |  |  |  |

외래키: project_id → projects.id, user_id → users.id

## permissions

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| code | TEXT | N |  |  |  |
| description | TEXT | Y |  |  |  |

## project_members

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| user_id | INTEGER | N |  |  |  |
| role_id | INTEGER | N |  |  |  |
| joined_at | TEXT | N |  |  |  |

외래키: role_id → roles.id, user_id → users.id, project_id → projects.id

## projects

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_key | TEXT | N |  |  |  |
| name | TEXT | N |  |  |  |
| customer_name | TEXT | Y |  |  |  |
| project_type | TEXT | N |  |  | SI, AX, RAG, AGENT, DATA, CLOUD, OPERATION |
| description | TEXT | Y |  |  |  |
| start_date | TEXT | Y |  |  |  |
| end_date | TEXT | Y |  |  |  |
| status | TEXT | N | 'ACTIVE' |  | PLANNED, ACTIVE, CLOSED |
| evidence_retention_days | INTEGER | N | 1825 |  |  |
| settings_json | TEXT | N | '{}' |  | copilot_enabled, llm_external_allowed 등 |
| created_by | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: created_by → users.id

## quality_areas

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| policy_id | INTEGER | N |  |  |  |
| area_code | TEXT | N |  |  |  |
| weight | REAL | N |  |  |  |

외래키: policy_id → quality_policies.id

## quality_metrics

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| policy_id | INTEGER | N |  |  |  |
| metric_code | TEXT | N |  |  |  |
| metric_name | TEXT | N |  |  |  |
| category | TEXT | N |  |  | area_code |
| direction | TEXT | N |  |  | HIGHER, LOWER |
| unit | TEXT | Y |  |  |  |
| formula_definition | TEXT | N |  |  |  |
| target_value | REAL | N |  |  |  |
| warning_value | REAL | N |  |  |  |
| blocking_value | REAL | N |  |  |  |
| weight | REAL | N | 1 |  |  |
| mandatory | INTEGER | N | 0 |  |  |
| enabled | INTEGER | N | 1 |  |  |

외래키: policy_id → quality_policies.id

## quality_policies

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| version | INTEGER | N |  |  |  |
| policy_name | TEXT | N |  |  |  |
| template_code | TEXT | Y |  |  |  |
| status | TEXT | N | 'DRAFT' |  | DRAFT, ACTIVE, RETIRED |
| na_redistribution | INTEGER | N | 1 |  | 1: N/A 영역 가중치를 측정된 영역에 재분배 |
| effective_from | TEXT | Y |  |  |  |
| change_reason | TEXT | Y |  |  |  |
| created_by | INTEGER | Y |  |  |  |
| approved_by | INTEGER | Y |  |  |  |
| approved_at | TEXT | Y |  |  |  |
| created_at | TEXT | N |  |  |  |

외래키: approved_by → users.id, created_by → users.id, project_id → projects.id

## quality_snapshots

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| policy_id | INTEGER | Y |  |  |  |
| policy_version | INTEGER | Y |  |  |  |
| environment_id | INTEGER | Y |  |  |  |
| period_start | TEXT | Y |  |  |  |
| period_end | TEXT | N |  |  |  |
| total_score | REAL | Y |  |  |  |
| gate_status | TEXT | N |  |  | PASS, WARN, FAIL, HOLD, NO_DATA |
| metrics_json | TEXT | N |  |  |  |
| trigger | TEXT | Y |  |  |  |
| calculated_by | INTEGER | Y |  |  |  |
| calculated_at | TEXT | N |  |  |  |

외래키: calculated_by → users.id, environment_id → environments.id, policy_id → quality_policies.id, project_id → projects.id

## reports

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| report_type | TEXT | N |  |  |  |
| format | TEXT | N |  |  | PDF, XLSX, CSV, JSON |
| title | TEXT | N |  |  |  |
| params_json | TEXT | N | '{}' |  |  |
| status | TEXT | N |  |  | QUEUED, RUNNING, SUCCEEDED, FAILED |
| job_id | INTEGER | Y |  |  |  |
| evidence_id | INTEGER | Y |  |  |  |
| error_message | TEXT | Y |  |  |  |
| created_by | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| completed_at | TEXT | Y |  |  |  |

외래키: created_by → users.id, evidence_id → evidence.id, project_id → projects.id

## requirements

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| requirement_key | TEXT | N |  |  |  |
| title | TEXT | N |  |  |  |
| description | TEXT | Y |  |  |  |
| priority | TEXT | N | 'MEDIUM' |  |  |
| status | TEXT | N | 'ACTIVE' |  |  |
| source_reference | TEXT | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: project_id → projects.id

## role_permissions

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| role_id | INTEGER | N |  | Y |  |
| permission_id | INTEGER | N |  | Y |  |

외래키: permission_id → permissions.id, role_id → roles.id

## roles

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| code | TEXT | N |  |  |  |
| name | TEXT | N |  |  |  |
| description | TEXT | Y |  |  |  |

## secrets

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| ref | TEXT | N |  |  |  |
| ciphertext | TEXT | N |  |  |  |
| created_at | TEXT | N |  |  |  |
| rotated_at | TEXT | Y |  |  |  |

## system_settings

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| key | TEXT | Y |  | Y |  |
| value_json | TEXT | N |  |  |  |
| updated_by | INTEGER | Y |  |  |  |
| updated_at | TEXT | N |  |  |  |

외래키: updated_by → users.id

## test_cases

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| suite_id | INTEGER | N |  |  |  |
| case_key | TEXT | N |  |  |  |
| title | TEXT | N |  |  |  |
| precondition | TEXT | Y |  |  |  |
| steps_json | TEXT | N | '[]' |  |  |
| input_data | TEXT | Y |  |  |  |
| expected_result | TEXT | Y |  |  |  |
| priority | TEXT | N | 'MEDIUM' |  | CRITICAL, HIGH, MEDIUM, LOW |
| mandatory | INTEGER | N | 1 |  |  |
| automation_type | TEXT | N | 'MANUAL' |  | MANUAL, AUTOMATED |
| external_key | TEXT | Y |  |  | 자동화 결과와 매칭할 외부 테스트 이름/ID |
| requirement_id | INTEGER | Y |  |  |  |
| version | INTEGER | N | 1 |  |  |
| status | TEXT | N | 'ACTIVE' |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: requirement_id → requirements.id, suite_id → test_suites.id

## test_results

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| test_run_id | INTEGER | N |  |  |  |
| test_case_id | INTEGER | Y |  |  |  |
| case_name | TEXT | N |  |  |  |
| result_status | TEXT | N |  |  | PASS, FAIL, BLOCKED, SKIPPED, NOT_RUN, ERROR |
| actual_result | TEXT | Y |  |  |  |
| duration_ms | INTEGER | Y |  |  |  |
| error_summary | TEXT | Y |  |  |  |
| browser | TEXT | Y |  |  |  |
| raw_result_ref | INTEGER | Y |  |  |  |
| executed_by | INTEGER | Y |  |  |  |
| executed_at | TEXT | Y |  |  |  |

외래키: executed_by → users.id, test_case_id → test_cases.id, test_run_id → test_runs.id

## test_runs

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| suite_id | INTEGER | Y |  |  |  |
| environment_id | INTEGER | Y |  |  |  |
| tool_integration_id | INTEGER | Y |  |  |  |
| job_id | INTEGER | Y |  |  |  |
| run_type | TEXT | N |  |  | AUTOMATED, MANUAL, IMPORTED |
| tool_type | TEXT | Y |  |  |  |
| tool_version | TEXT | Y |  |  |  |
| external_run_id | TEXT | Y |  |  |  |
| status | TEXT | N |  |  | RUNNING, COMPLETED, ERROR |
| summary_json | TEXT | N | '{}' |  |  |
| raw_result_ref | INTEGER | Y |  |  | evidence.id |
| started_at | TEXT | Y |  |  |  |
| completed_at | TEXT | Y |  |  |  |
| triggered_by | INTEGER | Y |  |  |  |
| commit_sha | TEXT | Y |  |  |  |
| correlation_id | TEXT | Y |  |  |  |
| created_at | TEXT | N |  |  |  |

외래키: triggered_by → users.id, tool_integration_id → tool_integrations.id, environment_id → environments.id, suite_id → test_suites.id, project_id → projects.id

## test_suites

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| name | TEXT | N |  |  |  |
| test_type | TEXT | N |  |  | FUNCTIONAL, API, UI, INTEGRATION, REGRESSION, PERFORMANCE, SECURITY, DATA, LLM, RAG, AGENT |
| description | TEXT | Y |  |  |  |
| version | INTEGER | N | 1 |  |  |
| status | TEXT | N | 'ACTIVE' |  |  |
| integration_id | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: integration_id → tool_integrations.id, project_id → projects.id

## tool_integrations

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| project_id | INTEGER | N |  |  |  |
| tool_type | TEXT | N |  |  |  |
| display_name | TEXT | N |  |  |  |
| endpoint | TEXT | Y |  |  |  |
| credential_secret_ref | TEXT | Y |  |  |  |
| config_json | TEXT | N | '{}' |  |  |
| tool_version | TEXT | Y |  |  |  |
| connection_status | TEXT | N | 'NOT_CONFIGURED' |  | NOT_CONFIGURED, UNKNOWN, CONNECTED, ERROR, DISABLED |
| last_checked_at | TEXT | Y |  |  |  |
| last_error | TEXT | Y |  |  |  |
| last_success_run_at | TEXT | Y |  |  |  |
| environment_id | INTEGER | Y |  |  |  |
| enabled | INTEGER | N | 1 |  |  |
| license_note | TEXT | Y |  |  |  |
| created_by | INTEGER | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
| deleted_at | TEXT | Y |  |  |  |

외래키: created_by → users.id, environment_id → environments.id, project_id → projects.id

## user_roles

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| user_id | INTEGER | N |  | Y |  |
| role_id | INTEGER | N |  | Y |  |

외래키: role_id → roles.id, user_id → users.id

## users

| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |
|---|---|---|---|---|---|
| id | INTEGER | Y |  | Y |  |
| username | TEXT | N |  |  |  |
| password_hash | TEXT | Y |  |  |  |
| sso_subject | TEXT | Y |  |  |  |
| display_name | TEXT | N |  |  |  |
| email | TEXT | Y |  |  |  |
| status | TEXT | N | 'ACTIVE' |  | ACTIVE, DISABLED |
| must_change_password | INTEGER | N | 0 |  |  |
| failed_logins | INTEGER | N | 0 |  |  |
| locked_until | TEXT | Y |  |  |  |
| password_changed_at | TEXT | Y |  |  |  |
| last_login_at | TEXT | Y |  |  |  |
| created_at | TEXT | N |  |  |  |
| updated_at | TEXT | N |  |  |  |
