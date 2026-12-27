"""Regression tests for image, cash-flow and numerical helpers."""

from base64 import b64decode
from io import BytesIO
from xml.etree import ElementTree

import numpy as np
import pytest
from matplotlib.figure import Figure
from PIL import Image

from moodpy import graphics, matfin, tools


@pytest.mark.parametrize("fmt", ["png", "jpeg"])
def test_fig2str_encodes_the_requested_image_format(fmt):
    figure = Figure(figsize=(2, 1))
    figure.subplots().plot([0, 1], [1, 0])

    header, payload = graphics.fig2str(figure, fmt=fmt).split(",", 1)
    assert header == f"data:image/{fmt};base64"
    with Image.open(BytesIO(b64decode(payload, validate=True))) as image:
        assert image.format == fmt.upper()
        image.load()


def test_missing_matplotlib_is_reported_before_rendering(monkeypatch):
    monkeypatch.setattr(graphics, "_HAS_MATPLOTLIB", False)
    with pytest.raises(ImportError, match="matplotlib"):
        graphics.fig2str(None)
    with pytest.raises(ImportError, match="matplotlib"):
        graphics.encodePlot([1, 2])


@pytest.mark.parametrize("kind", ["plot", "image"])
def test_embedded_file_matches_saved_png(kind, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    if kind == "plot":
        name, data = graphics.encodePlot([1, 2], [3, 4])
    else:
        name, data = graphics.encodeGraf(Image.new("RGB", (2, 3), "red"))

    tag = ElementTree.fromstring(graphics.tagImg(name)).find("img")
    file = ElementTree.fromstring(graphics.fileImg(name, data))
    assert tag.get("src") == "@@PLUGINFILE@@/" + name
    assert file.tag == "file" and file.get("name") == name
    assert file.get("encoding") == "base64"
    decoded = b64decode(file.text, validate=True)
    assert decoded == (tmp_path / "temp" / name).read_bytes()
    with Image.open(BytesIO(decoded)) as image:
        assert image.format == "PNG"
        image.verify()


def test_vpn_discounts_only_future_flows():
    # -100 + 55 / 1.1 + 121 / 1.1**2 = 50
    assert matfin.VPN([-100, 55, 121], 0.1)["VPN"] == pytest.approx(50)


def test_tir_with_and_without_a_positive_return():
    # -100 * 1.1**2 + 30 * 1.1 + 88 = 0
    assert matfin.TIR([-100, 30, 88])["TIR"] == pytest.approx(0.1)
    assert matfin.TIR([-100, -30, -88])["TIR"] is None


@pytest.mark.parametrize("frequency, label", [(None, "Periodo"), (12, "Mensual")])
def test_cash_flow_tables_keep_periods_and_signs(frequency, label):
    flows = [-100, 30, 88]
    horizontal = ElementTree.fromstring(matfin.tab_flux(flows, f=frequency))
    vertical = ElementTree.fromstring(
        matfin.tab_flux_vertical(flows, f=frequency)["tab"]
    )
    labels = ["Inversión", f"{label} 1", f"{label} 2"]
    assert [cell.text.strip() for cell in horizontal.iter("th")] == labels
    assert [cell.text.strip() for cell in horizontal.iter("td")] == [
        r"-\$100",
        r"\$30",
        r"\$88",
    ]
    assert [[cell.text.strip() for cell in row] for row in vertical.iter("tr")] == [
        ["Inversión", "-$100"],
        [f"{label} 1", "$30"],
        [f"{label} 2", "$88"],
    ]


def test_gen_rates_retries_zero_and_converts_annual_percent(monkeypatch):
    draws = iter([0, 12])
    monkeypatch.setattr(np.random, "poisson", lambda mean: next(draws))
    assert matfin.gen_rates(0.12, f=4) == pytest.approx(
        {"r": 0.12, "j": 0.03, "r_pct": 12, "j_pct": 3}
    )


def test_legacy_whitespace_input_can_return_a_list():
    assert tools.txt2arr("  -1  2.5\t3  ", array=False) == [-1, 2.5, 3]


def test_matlabfy_keeps_row_boundaries_in_both_layouts():
    class Matrix(np.ndarray):
        def nrows(self):
            return self.shape[0]

        def ncols(self):
            return self.shape[1]

    matrix = np.array([[1, -2, 3], [4, 5, 6]]).view(Matrix)
    assert tools.matlabfy(matrix) == "[1,-2,3;\n4,5,6]"
    assert tools.matlabfy(matrix, vector=True) == "[1,-2,3;4,5,6]"


def test_round_normal_retries_outliers_and_accepts_rounded_endpoints(monkeypatch):
    draws = iter([[0, 0, 1.1], [-0.1, 1, 1], [-0.04, 0.26, 1.04]])
    monkeypatch.setattr(np.random, "normal", lambda **kwargs: next(draws))
    sample = tools.round_normal(size=3, a=0, b=1, d=1)
    np.testing.assert_array_equal(sample, [0, 0.3, 1])


@pytest.mark.parametrize("options", [{"percent": True}, {"error": 2}])
def test_nm_rejects_overflow_from_finite_inputs(options):
    with pytest.raises(ValueError, match="overflow"):
        tools.NM(1e308, **options)
