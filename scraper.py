"""
Scraper de promocoes do Mercado Livre com link de afiliado.
Uso: python scraper.py
Gera: ofertas_YYYYMMDD_HHMM.csv e ofertas_YYYYMMDD_HHMM.json
"""

import json
import csv
import time
import os
import requests
from datetime import datetime
from playwright.sync_api import sync_playwright

# --- CONFIGURACAO ------------------------------------------------------------
AFFILIATE_ID    = "THIADIEL2006"
DESCONTO_MINIMO = 20
MAX_PAGINAS     = 3
HEADLESS        = True

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://btipepxvweyordzkogem.supabase.co")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "sb_publishable_c3TjOhb1XFGtUWLn_30dKg_Kskhkmil")

# Tempo maximo restante para incluir o produto (segundos). None = sem filtro.
# Para GitHub Actions (roda a cada 5 min), use 300 ou None.
# Para rodar local em loop, use 60.
TEMPO_MAX_SEG = int(os.getenv("TEMPO_MAX_SEG", "300"))
# -----------------------------------------------------------------------------


def build_affiliate_link(url: str, affiliate_id: str) -> str:
    if not affiliate_id or affiliate_id == "SEU_ID_AQUI":
        return url
    clean = url.split("?")[0]
    return f"{clean}?matt_tool=afiliados&matt_word={affiliate_id}"


def parse_price(text: str) -> float | None:
    try:
        digits = text.replace("R$", "").replace(".", "").replace(",", ".").strip()
        return float(digits)
    except Exception:
        return None


def tempo_em_segundos(hms: str) -> int:
    """Converte 'HH:MM:SS' em total de segundos. Retorna -1 se invalido."""
    try:
        partes = hms.split(":")
        h, m, s = int(partes[0]), int(partes[1]), int(partes[2])
        return h * 3600 + m * 60 + s
    except Exception:
        return -1


def parse_discount(text: str) -> int:
    """Extrai numero de '56% OFF' -> 56"""
    try:
        return int(text.replace("%", "").replace("OFF", "").replace("-", "").strip())
    except ValueError:
        return 0


def scrape_ofertas() -> list[dict]:
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="pt-BR",
        )
        page = context.new_page()

        for num_pagina in range(1, MAX_PAGINAS + 1):
            url = f"https://www.mercadolivre.com.br/ofertas?promotion_type=lightning&page={num_pagina}"
            print(f"[{num_pagina}/{MAX_PAGINAS}] Acessando {url}")

            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            time.sleep(2)

            cards = page.query_selector_all("div.andes-card")
            print(f"  -> {len(cards)} cards encontrados")

            for card in cards:
                try:
                    # Link e titulo
                    link_el   = card.query_selector("a.poly-component__title")
                    titulo_el = link_el  # o texto do <a> e o titulo

                    if not link_el:
                        continue

                    titulo   = link_el.inner_text().strip()
                    link_raw = link_el.get_attribute("href") or ""

                    # Preco atual (pega o fraction do preco corrente, nao do riscado)
                    preco_atual_el = card.query_selector(
                        "div.poly-price__current .andes-money-amount__fraction"
                    )
                    preco = parse_price(preco_atual_el.inner_text()) if preco_atual_el else None

                    # Preco original (riscado)
                    preco_orig_el = card.query_selector(
                        "s.andes-money-amount--previous .andes-money-amount__fraction"
                    )
                    preco_original = parse_price(preco_orig_el.inner_text()) if preco_orig_el else None

                    # Desconto (ex: "56% OFF")
                    desconto_el = card.query_selector(
                        "span.poly-price__disc_label, span.andes-money-amount__discount"
                    )
                    desconto_pct = parse_discount(desconto_el.inner_text()) if desconto_el else 0

                    if desconto_pct < DESCONTO_MINIMO:
                        continue

                    # Destaque (ex: "OFERTA DO DIA")
                    destaque_el = card.query_selector("span.poly-component__highlight")
                    destaque = destaque_el.inner_text().strip() if destaque_el else ""

                    # Timer do relampago (ex: "Oferta Relampago termina em 3 de junho de 2.026 as 21 horas e 0 minutos")
                    timer_el = card.query_selector(
                        "div.poly-component__highlight-countdown span.andes-visually-hidden"
                    )
                    timer_texto = timer_el.inner_text().strip() if timer_el else ""

                    # Tempo restante em HH:MM:SS lendo os digitos visuais
                    tempo_restante = ""
                    blocos = card.query_selector_all("div.poly-countdown__block")
                    if blocos:
                        partes = []
                        for bloco in blocos:
                            digitos = bloco.query_selector_all(
                                "span.poly-countdown__digit--static, span.poly-countdown__digit--current"
                            )
                            # cada bloco tem 2 digitos; pega o --current se existir, senao --static
                            vals = []
                            rollers = bloco.query_selector_all("div.poly-countdown__roller-container")
                            for roller in rollers:
                                current = roller.query_selector("span.poly-countdown__digit--current")
                                static  = roller.query_selector("span.poly-countdown__digit--static")
                                d = current or static
                                if d:
                                    vals.append(d.inner_text().strip())
                            partes.append("".join(vals))
                        tempo_restante = ":".join(partes)  # ex: "00:18:56"

                    # Filtra por tempo restante
                    if tempo_restante and TEMPO_MAX_SEG and tempo_em_segundos(tempo_restante) > TEMPO_MAX_SEG:
                        continue

                    link_afiliado = build_affiliate_link(link_raw, AFFILIATE_ID)

                    results.append({
                        "titulo":          titulo,
                        "preco":           preco,
                        "preco_original":  preco_original,
                        "desconto_pct":    desconto_pct,
                        "destaque":        destaque,
                        "timer_texto":     timer_texto,
                        "tempo_restante":  tempo_restante,
                        "link":            link_raw,
                        "link_afiliado":   link_afiliado,
                        "coletado_em":     datetime.now().isoformat(timespec="seconds"),
                    })

                except Exception:
                    continue

        browser.close()

    results.sort(key=lambda x: x["desconto_pct"], reverse=True)
    return results


def registrar_log(cards_total: int, ofertas_salvas: int, status: str, erro: str = "") -> None:
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    requests.post(
        f"{SUPABASE_URL}/rest/v1/logs",
        headers=headers,
        json=[{
            "cards_total":    cards_total,
            "ofertas_salvas": ofertas_salvas,
            "status":         status,
            "erro":           erro,
        }],
        timeout=10,
    )


def salvar_supabase(dados: list[dict]) -> None:
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    # Upsert: atualiza se o link ja existe, insere se nao existe
    resp = requests.post(
        f"{SUPABASE_URL}/rest/v1/ofertas",
        headers=headers,
        json=dados,
        timeout=15,
    )
    if resp.status_code in (200, 201):
        print(f"Supabase: {len(dados)} registros salvos.")
    else:
        print(f"Supabase erro {resp.status_code}: {resp.text[:200]}")


def salvar(dados: list[dict]) -> None:
    ts = datetime.now().strftime("%Y%m%d_%H%M")

    json_path = f"ofertas_{ts}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    print(f"Salvo: {json_path}")

    csv_path = f"ofertas_{ts}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=dados[0].keys())
        writer.writeheader()
        writer.writerows(dados)
    print(f"Salvo: {csv_path}")


if __name__ == "__main__":
    print("=== Scraper ML Promocoes ===")
    try:
        ofertas = scrape_ofertas()
        print(f"\nTotal com >={DESCONTO_MINIMO}% de desconto: {len(ofertas)}")

        if ofertas:
            salvar(ofertas)
            salvar_supabase(ofertas)
            print("\nTop 5 ofertas:")
            for o in ofertas[:5]:
                titulo = o["titulo"][:55]
                print(f"  [{o['desconto_pct']}%] {titulo} - R$ {o['preco']}")
        else:
            print("Nenhuma oferta encontrada no filtro de tempo.")

        registrar_log(
            cards_total=MAX_PAGINAS * 49,
            ofertas_salvas=len(ofertas),
            status="sucesso",
        )
    except Exception as e:
        print(f"ERRO: {e}")
        registrar_log(cards_total=0, ofertas_salvas=0, status="erro", erro=str(e))
