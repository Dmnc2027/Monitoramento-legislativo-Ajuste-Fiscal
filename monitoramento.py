import requests
import re
import unicodedata
from datetime import datetime

# MONITORAMENTO LEGISLATIVO - AJUSTE FISCAL
# Primeira versão: Câmara dos Deputados

API = "https://dadosabertos.camara.leg.br/api/v2/proposicoes"

TEMAS_PEC = {
    "Limite de crescimento das despesas": [
        "crescimento real das despesas",
        "limite de crescimento das despesas",
        "arcabouço fiscal",
        "divida publica"
    ],
    "Emendas parlamentares": [
        "reducao das emendas parlamentares",
        "limite para emendas parlamentares",
        "corte de emendas parlamentares"
    ],
    "Fundos partidário e eleitoral": [
        "reducao do fundo partidario",
        "reducao do fundo eleitoral",
        "corte do fundo eleitoral"
    ],
    "Fundeb": [
        "fundeb alimentacao escolar",
        "fundeb transporte escolar",
        "fundeb tempo integral"
    ],
    "Despesas administrativas": [
        "reducao das despesas administrativas",
        "corte de despesas administrativas"
    ],
    "Vinculações orçamentárias": [
        "novas vinculacoes de receitas",
        "pisos obrigatorios de despesas",
        "vedacao de vinculacao de receitas"
    ],
    "Precatórios": [
        "negociacao de precatorios",
        "antecipacao de precatorios",
        "pagamento de precatorios"
    ],
    "Fundo de investimentos": [
        "fundo de investimentos",
        "economia de despesas investimentos"
    ]
}

TEMAS_PL = {
    "Tributação das big techs": [
        "plataformas digitais",
        "big techs",
        "contribuicao digital"
    ],
    "CSLL dos bancos": [
        "csll instituicoes financeiras",
        "contribuicao social bancos",
        "csll bancos"
    ],
    "Tributação da renda agrícola": [
        "renda agricola altas rendas",
        "rendimentos atividade rural",
        "tributacao minima atividade rural"
    ],
    "Benefícios tributários": [
        "reducao de beneficios fiscais",
        "corte de beneficios tributarios",
        "divida publica beneficios fiscais"
    ],
    "Compensação tributária": [
        "compensacao cruzada",
        "compensacao tributaria previdenciaria",
        "restricao a compensacao tributaria"
    ]
}


def normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(
        c for c in texto
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", texto)


def identificar_temas(texto, tipo):
    texto = normalizar(texto)

    temas = TEMAS_PEC if tipo == "PEC" else TEMAS_PL

    encontrados = []

    termos_tributarios = [
        "tribut",
        "impost",
        "contribuicao",
        "incidencia",
        "arrecadacao",
        "fiscal"
    ]

    for tema, palavras in temas.items():

        correspondencia = any(
            normalizar(p) in texto
            for p in palavras
        )

        if not correspondencia:
            continue

        if tema == "Tributação das big techs":

            contexto_tributario = any(
                termo in texto
                for termo in termos_tributarios
            )

            if not contexto_tributario:
                continue

        encontrados.append(tema)

    return encontrados

def consultar_camara(tipo, ano):

    parametros = {
        "siglaTipo": tipo,
        "dataInicio": "2026-12-07",
        "dataFim": datetime.now().strftime("%Y-%m-%d"),
        "itens": 100,
        "ordem": "ASC",
        "ordenarPor": "id"
    }

    proposicoes = []
    url = API
    paginas = 0

    while url:

        resposta = requests.get(
            url,
            params=parametros,
            timeout=30
        )

        resposta.raise_for_status()

        resultado = resposta.json()

        proposicoes.extend(
            resultado.get("dados", [])
        )

        proxima_pagina = next(
            (
                link.get("href")
                for link in resultado.get("links", [])
                if link.get("rel") == "next"
            ),
            None
        )

        url = proxima_pagina

        # Os links de paginacao ja incluem os parametros
        parametros = None

        paginas += 1

        if paginas > 1000:
            raise RuntimeError(
                "Limite de seguranca de paginacao atingido"
            )

    print(
        f"{tipo}: {len(proposicoes)} proposicoes consultadas"
    )

    return proposicoes

def consultar_senado(tipo):

    url = "https://legis.senado.leg.br/dadosabertos/processo"

    parametros = {
        "dataInicioApresentacao": "2026-12-07",
        "dataFimApresentacao": datetime.now().strftime("%Y-%m-%d"),
        "casa": "SF"
    }

    resposta = requests.get(
        url,
        params=parametros,
        headers={"Accept": "application/json"},
        timeout=60
    )

    resposta.raise_for_status()

    dados = resposta.json()

    if not isinstance(dados, list):
        raise ValueError(
            "Formato inesperado na resposta do Senado"
        )

    print(
        f"Senado: {len(dados)} registros recebidos "
        f"para o periodo consultado"
    )

    for item in dados:
        print(
            "Registro Senado:",
            item.get("identificacao"),
            "| Data:",
            item.get("dataApresentacao"),
            "| Casa:",
            item.get("casaIdentificadora")
        )

    proposicoes = []

    for item in dados:

        identificacao = item.get("identificacao", "")

        if not identificacao.startswith(tipo + " "):
            continue

        if item.get("casaIdentificadora") != "SF":
            continue

        data_apresentacao = item.get(
            "dataApresentacao", ""
        )

        if not data_apresentacao:
            continue

        if data_apresentacao[:10] < "2026-12-07":
            continue

        proposicoes.append(item)

    print(
        f"Senado - {tipo}: "
        f"{len(proposicoes)} proposicoes consultadas"
    )

    return proposicoes

def executar():
    print("Iniciando monitoramento legislativo")

    ano = datetime.now().year

    for tipo in ["PEC", "PL", "PLP"]:

        print(f"\nConsultando {tipo}")

        proposicoes = consultar_camara(tipo, ano)

        for proposicao in proposicoes:

            ementa = proposicao.get("ementa", "")

            temas = identificar_temas(ementa, tipo)

            if temas:

                print("\nPROPOSICAO POTENCIALMENTE RELEVANTE")

                print(
                    f"Proposicao: {tipo} "
                    f"{proposicao.get('numero')}/{ano}"
                )

                print(f"Ementa: {ementa}")

                print("Temas identificados:")

                for tema in temas:
                    print(f"- {tema}")

                print(
                    f"Link: {proposicao.get('uri')}"
                )

    print("\nIniciando consulta ao Senado Federal")

    for tipo in ["PEC", "PL", "PLP"]:

        print(f"\nConsultando Senado - {tipo}")

        proposicoes = consultar_senado(tipo)

        for proposicao in proposicoes:

            ementa = proposicao.get("ementa", "")

            temas = identificar_temas(ementa, tipo)

            if temas:

                print("\nPROPOSICAO POTENCIALMENTE RELEVANTE")

                print(
                    f"Proposicao: "
                    f"{proposicao.get('identificacao')}"
                )

                print(f"Ementa: {ementa}")

                print("Temas identificados:")

                for tema in temas:
                    print(f"- {tema}")

                print(
                    "Link: "
                    f"https://legis.senado.leg.br/dadosabertos/processo/"
                    f"{proposicao.get('id')}"
                )
    
    print("\nMonitoramento concluido")


if __name__ == "__main__":
    executar()
