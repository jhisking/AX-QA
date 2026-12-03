"""실제 Great Expectations(GX Core) 검증 실행 → 결과 JSON 을 AXQA_RESULT_FILE 에 저장한다."""
import json
import os

import great_expectations as gx
import pandas as pd

df = pd.DataFrame({"emp_no": [1, 2, 3, 4, None], "age": [25, 31, 47, 130, 38], "dept": ["QA", "DEV", "QA", "PM", "DEV"]})
context = gx.get_context(mode="ephemeral")
source = context.data_sources.add_pandas("hr")
asset = source.add_dataframe_asset("employees")
batch_def = asset.add_batch_definition_whole_dataframe("all")
suite = context.suites.add(gx.ExpectationSuite(name="employees_suite"))
suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="emp_no"))
suite.add_expectation(gx.expectations.ExpectColumnValuesToBeBetween(column="age", min_value=18, max_value=70))
suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(column="dept", value_set=["QA", "DEV", "PM"]))
suite.add_expectation(gx.expectations.ExpectTableRowCountToEqual(value=5))
vd = context.validation_definitions.add(gx.ValidationDefinition(name="employees_vd", data=batch_def, suite=suite))
result = vd.run(batch_parameters={"dataframe": df})
with open(os.environ["AXQA_RESULT_FILE"], "w", encoding="utf-8") as f:
    json.dump(result.to_json_dict(), f, ensure_ascii=False)
print("success:", result.success)
