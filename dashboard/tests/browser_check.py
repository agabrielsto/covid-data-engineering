"""Browser smoke test against a running API and Vite server with real Gold data."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SCREENSHOTS = ROOT / "docs" / "screenshots"
URL = os.getenv("DASHBOARD_URL", "http://127.0.0.1:5173")


def main():
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport={"width": 1440, "height": 1000}, device_scale_factor=1
        )
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: (
                errors.append(message.text) if message.type == "error" else None
            ),
        )
        page.goto(URL, wait_until="networkidle", timeout=60000)
        page.get_by_role("heading", name="Visão global").wait_for(timeout=30000)
        page.locator("canvas").first.wait_for()
        page.wait_for_timeout(1000)
        page.screenshot(path=str(SCREENSHOTS / "visao-global.png"), full_page=True)
        page.get_by_role("button", name="Mortes", exact=True).click()
        page.get_by_label("Período").select_option("90")
        page.get_by_label("Filtrar ranking por continente").select_option(index=1)
        page.get_by_label("Ordenar por").select_option("fatality_rate")
        with page.expect_download() as download:
            page.get_by_role("button", name="Exportar CSV").click()
        assert download.value.suggested_filename.endswith(".csv")
        page.get_by_role("link", name="Países", exact=True).click()
        page.get_by_role("heading", name="Análise por país").wait_for()
        page.get_by_label("Pesquisar País principal").fill("BRA")
        with page.expect_response(
            lambda r: "/api/country-history?" in r.url and "code=BRA" in r.url,
            timeout=30000,
        ) as response:
            page.get_by_label("País principal", exact=True).select_option("BRA")
        assert response.value.json()["BRA"]["status"] == "available"
        page.get_by_role(
            "img", name="Evolução histórica dos países selecionados"
        ).wait_for(timeout=30000)
        page.get_by_label("Indicador histórico").select_option("deaths_per_million")
        page.get_by_label("Indicador histórico").select_option("total_cases")
        page.get_by_label("Pesquisar País principal").blur()
        page.wait_for_timeout(600)
        page.screenshot(path=str(SCREENSHOTS / "analise-paises.png"), full_page=True)
        page.get_by_role("link", name="Continentes", exact=True).click()
        page.get_by_role("heading", name="Análise continental").wait_for()
        page.get_by_label("Indicador continental").select_option("fatality_rate")
        page.get_by_role("link", name="Qualidade dos dados", exact=True).click()
        page.get_by_role("heading", name="Qualidade dos dados").wait_for()
        page.get_by_label("Tabela de qualidade").select_option("daily")
        page.get_by_role("link", name="Pipeline", exact=True).click()
        page.get_by_role("heading", name="Pipeline de dados").wait_for()
        mobile = browser.new_page(
            viewport={"width": 390, "height": 844}, device_scale_factor=1
        )
        mobile.goto(URL, wait_until="networkidle", timeout=60000)
        mobile.get_by_role("heading", name="Visão global").wait_for(timeout=30000)
        mobile.wait_for_timeout(800)
        assert mobile.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        mobile.screenshot(
            path=str(SCREENSHOTS / "visao-global-mobile.png"), full_page=True
        )
        browser.close()
        assert not errors, errors
    print("Navegação, filtros, exportação, gráficos e layout móvel verificados.")


if __name__ == "__main__":
    main()
