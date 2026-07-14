from tests.stability.tts_hygiene import check_text, check_many, OVER_20, MARKDOWN, THINK_TAG


def test_clean_short_sentence_passes():
    assert check_text("取送任务已开启，正在为您拿取冰可乐。") == []


def test_over_20chars_per_clause_flagged():
    # 单句超 20 字（按标点切分后某段 >20）
    long_clause = "这是一句远远超过二十个字的长句子用来测试单句长度限制的触发"
    assert OVER_20 in check_text(long_clause)


def test_multi_clause_each_under_20_passes():
    # 多句拼接，每句 ≤20，合规
    assert check_text("好的，这就去拿。冰可乐给您，请拿好。") == []


def test_markdown_flagged():
    assert MARKDOWN in check_text("好的**这就去**")


def test_think_tag_flagged():
    assert THINK_TAG in check_text("<think>reasoning</think>好的")


def test_check_many_aggregates():
    texts = ["好的", "这句**有 markdown**"]
    violations = check_many(texts)
    assert MARKDOWN in violations
    assert OVER_20 not in violations
