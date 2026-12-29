from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import (
    drill_blocks, remap_blocks,
)


def test_drill_blocks_follow_hour_chart_timeframe():
    assert len(drill_blocks(60)) == 24
    assert len(drill_blocks(30)) == 48
    assert len(drill_blocks(1)) == 96                       # minimal 15 menit
    assert drill_blocks(60)[0]["title"] == "08:00 - 09:00"
    assert drill_blocks(45)[-1]["title"] == "07:15 - 08:00"


def test_remap_keeps_time_range():
    assert remap_blocks([2], 60, 30) == [4, 5]
    assert remap_blocks([4, 5], 30, 60) == [2]
    assert remap_blocks([23], 60, 240) == [5]
