"""Great Expectations(GX Core 1.x) 검증 예제. 결과를 AXQA_RESULT_FILE 경로에 JSON 으로 저장한다.
원본 데이터는 저장하지 않고 검증 결과만 넘긴다.
"""
import json
import os

import great_expectations as gx
import pandas as pd

df = pd.read_csv(os.environ.get("DATA_FILE", "customers.csv"))
context = gx.get_context(mode="ephemeral")
batch = context.data_sources.add_pandas("src").add_dataframe_asset("customers").add_batch_definition_whole_dataframe("all").get_batch(
    batch_parameters={"dataframe": df})
suite = gx.ExpectationSuite(name="customers_suite")
suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="id"))
suite.add_expectation(gx.expectations.ExpectColumnValuesToBeUnique(column="email"))
result = batch.validate(suite)

with open(os.environ["AXQA_RESULT_FILE"], "w", encoding="utf-8") as fh:
    json.dump(result.to_json_dict(), fh, ensure_ascii=False)
print("success:", result.success)
