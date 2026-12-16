"""Smoke test for the static preview built with VITE_STATIC_DATA=true."""

import os

from playwright.sync_api import sync_playwright


def main():
    url = os.getenv("DASHBOARD_URL", "http://127.0.0.1:4173/covid-data-engineering/")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda msg: errors.append(msg.text) if msg.type == "error" else None,
        )
        page.goto(url, wait_until="networkidle", timeout=60000)
        page.get_by_role("heading", name="Visão global").wait_for(timeout=30000)
        page.get_by_text("Snapshot carregado", exact=True).wait_for()
        page.get_by_role("link", name="Países", exact=True).click()
        page.get_by_role(
            "img", name="Evolução histórica dos países selecionados"
        ).wait_for(timeout=30000)
        page.get_by_role("link", name="Continentes", exact=True).click()
        page.get_by_role("heading", name="Análise continental").wait_for()
        page.get_by_role("link", name="Qualidade dos dados", exact=True).click()
        page.get_by_role("heading", name="Qualidade dos dados").wait_for()
        page.get_by_role("link", name="Pipeline", exact=True).click()
        page.get_by_role("heading", name="Pipeline de dados").wait_for()
        browser.close()
        assert not errors, errors
    print("Versão estática verificada.")


if __name__ == "__main__":
    main()
