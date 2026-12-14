from cpigraph.pipeline.verify_release import verify

def test_four_check_values():
    assert [(r["Index"],r["Published YoY %"]) for r in verify()]==[
        ("109.49","5.54"),("110.05","6.09"),("112.78","8.51"),("111.01","7.29")]
