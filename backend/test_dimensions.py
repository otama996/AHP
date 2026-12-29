import pytest
from analysis_engine import Result, validate
from dimensions import DIMENSIONS


def sample(name, indicator, direction="支持"):
    return Result.model_validate({"findings":[dict(dimension=name,indicator=indicator,
        direction=direction,observation="测试",evidence=[dict(id="a",quote="样本")])]})


@pytest.mark.parametrize("name", DIMENSIONS)
def test_dimension_isolation(name):
    rows = [{"id":"a","text":"样本"}]
    indicators = list(DIMENSIONS[name].indicators)
    for indicator in indicators:
        validate("conversation", rows, sample(name,indicator))
    outside = next(iter(next(d.indicators for d in DIMENSIONS.values() if d.name!=name)))
    with pytest.raises(ValueError,match="indicator"):
        validate("conversation",rows,sample(name,outside))
    inputs = sample(name,indicators[0]).model_dump()["findings"]
    for stage in ("aggregate","profile"):
        for changed in (sample(name,indicators[0],"反例"), sample(name,indicators[1])):
            with pytest.raises(ValueError,match="Citation"):
                validate(stage,inputs,changed)
