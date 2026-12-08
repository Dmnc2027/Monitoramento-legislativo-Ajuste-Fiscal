"""Monitoramento de propostas fiscais: Câmara e Senado. Python 3.12, requests.
Fase de validação: imprime candidatos, não envia alertas.
"""
import os
import json
from pathlib import Path
import re
import unicodedata
from datetime import date
import requests
from io import BytesIO
from pypdf import PdfReader

INICIO = "2026-12-07"
CAMARA = "https://dadosabertos.camara.leg.br/api/v2/proposicoes"
SENADO = "https://legis.senado.leg.br/dadosabertos/processo"
SESSION = requests.Session()
SESSION.headers.update({"Accept": "application/json", "User-Agent": "monitoramento-legislativo/1.0"})

# Cada tema exige pelo menos um termo de CADA grupo; os termos podem ocorrer
# em posições diferentes, portanto o resultado é apenas um candidato à revisão.
REGRAS = {
 "PEC": {
  "Limite de crescimento das despesas": [["despesa", "gasto", "arcabouco fiscal"], ["crescimento real", "limite de crescimento", "teto de crescimento"]],
  "Emendas parlamentares": [["emenda parlamentar", "emendas parlamentares"], ["reduc", "limit", "corte", "diminu"]],
  "Fundos partidário e eleitoral": [["fundo partidario", "fundo eleitoral", "fundo especial de financiamento"], ["reduc", "limit", "corte", "diminu"]],
  "Fundeb": [["fundeb"], ["alimentacao escolar", "transporte escolar", "tempo integral", "jornada integral"]],
  "Despesas administrativas": [["despesa administrativa", "despesas administrativas", "gasto administrativo"], ["reduc", "limit", "corte", "diminu"]],
  "Vinculações orçamentárias": [["vinculacao de receita", "vinculacoes de receitas", "piso obrigatorio", "pisos de despesas"], ["ved", "proib", "restr", "criacao", "instituicao"]],
  "Precatórios": [["precatorio"], ["negoci", "acordo", "antecip", "valor devido"]],
  "Fundo de investimentos": [["fundo de investimento", "fundo para investimentos"], ["economia de despesas", "reducao de despesas", "contencao de gastos"]],
 },
 "PL": {
  "Tributação das big techs": [["plataforma digital", "plataformas digitais", "economia digital", "big tech", "servicos digitais"], ["tribut", "contribuicao", "imposto", "incidencia"]],
  "CSLL dos bancos": [["csll", "contribuicao social sobre o lucro"], ["banco", "instituicao financeira", "instituicoes financeiras"], ["aliquota", "majoracao", "elevacao", "aumento"]],
  "Tributação da renda agrícola": [["atividade rural", "renda agricola", "rendimento rural"], ["altas rendas", "tributacao minima", "imposto de renda"]],
  "Benefícios tributários": [["beneficio fiscal", "beneficios fiscais", "beneficio tributario", "incentivo fiscal"], ["reduc", "corte", "limit"]],
  "Compensação tributária": [["compensacao tributaria", "compensacao cruzada", "compensacao de tributos"], ["restr", "ved", "limit", "contribuicoes previdenciarias"]],
 }
}

ARQUIVO_CONTROLE = Path("proposicoes_examinadas.json")


def carregar_controle():

    if not ARQUIVO_CONTROLE.exists():
        return {"camara": {}, "senado": {}}

    with open(ARQUIVO_CONTROLE, "r", encoding="utf-8") as arquivo:
        dados = json.load(arquivo)

    return dados


def salvar_controle(controle):

    with open(ARQUIVO_CONTROLE, "w", encoding="utf-8") as arquivo:
        json.dump(
            controle,
            arquivo,
            ensure_ascii=False,
            indent=2
        )

def normalizar(texto):
    texto = unicodedata.normalize("NFD", str(texto or "").lower())
    return re.sub(r"\s+", " ", "".join(c for c in texto if unicodedata.category(c) != "Mn"))

def separar_texto_normativo(texto):

    if not texto:
        return ""

    texto_normalizado = normalizar(texto)

    marcadores = [
        "justificacao",
        "justificativa"
    ]

    posicoes = []

    for marcador in marcadores:
        posicao = texto_normalizado.find(marcador)

        if posicao >= 0:
            posicoes.append(posicao)

    if posicoes:
        return texto[:min(posicoes)]

    return texto

def analisar_por_trechos(texto, tipo):

    if not texto:
        return {}

    texto = normalizar(texto)

    # Divide o documento em trechos menores
    tamanho = 1500
    sobreposicao = 300

    resultados = {}

    inicio = 0

    while inicio < len(texto):

        fim = min(inicio + tamanho, len(texto))

        trecho = texto[inicio:fim]

        temas = identificar(trecho, tipo)

        for tema in temas:

            if tema not in resultados:
                resultados[tema] = []

            resultados[tema].append(
                trecho[:500]
            )

        if fim == len(texto):
            break

        inicio = fim - sobreposicao

    return resultados

def identificar(texto, tipo):
    texto = normalizar(texto)
    return [nome for nome, grupos in REGRAS["PEC" if tipo == "PEC" else "PL"].items()
            if all(any(normalizar(t) in texto for t in grupo) for grupo in grupos)]

def obter_json(url, params=None):
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    politica = Retry(
        total=4,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
        respect_retry_after_header=True
    )

    adaptador = HTTPAdapter(max_retries=politica)

    sessao = requests.Session()
    sessao.mount("https://", adaptador)

    sessao.headers.update({
        "Accept": "application/json"
    })

    resposta = sessao.get(
        url,
        params=params,
        timeout=60
    )

    resposta.raise_for_status()

    return resposta.json()

def camara(tipo):
    params = {
        "siglaTipo": tipo,
        "ano": 2026,
        "dataInicio": INICIO,
        "dataFim": date.today().isoformat(),
        "itens": 100,
        "ordem": "ASC",
        "ordenarPor": "id"
    }
    url = CAMARA
    vistos = set()
    while url:
        if url in vistos:
            raise RuntimeError("Paginação cíclica na Câmara")
        vistos.add(url)
        dados = obter_json(url, params)
        for item in dados.get("dados", []):
            yield item
        url = next((l.get("href") for l in dados.get("links", []) if l.get("rel") == "next"), None)
        params = None

def senado():
    # Endpoint já testado no histórico da configuração. Validar cobertura diariamente.
    dados = obter_json(SENADO, {"dataInicioApresentacao": INICIO,
                                   "dataFimApresentacao": date.today().isoformat(), "casa": "SF"})
    if not isinstance(dados, list):
        raise ValueError("Resposta inesperada do Senado")
    return [x for x in dados if x.get("casaIdentificadora") == "SF"
            and INICIO <= str(x.get("dataApresentacao", ""))[:10] <= date.today().isoformat()]

def extrair_texto_pdf(url):

    if not url:
        return ""

    try:
        resposta = SESSION.get(
            url,
            timeout=60
        )

        resposta.raise_for_status()

        if not resposta.content.startswith(b"%PDF"):
            print("Documento nao esta em formato PDF")
            return ""

        leitor = PdfReader(BytesIO(resposta.content))

        textos = []

        for pagina in leitor.pages:
            texto = pagina.extract_text() or ""
            textos.append(texto)

        texto_completo = "\n".join(textos)

        print(
            f"PDF processado: {len(leitor.pages)} paginas; "
            f"{len(texto_completo)} caracteres extraidos"
        )

        return texto_completo

    except Exception as erro:
        print(f"Erro na leitura do PDF: {erro}")
        return ""

def detalhes_camara(item):
    # Consulta metadados do inteiro teor; não extrai PDF/DOC nesta versão.
    detalhe = obter_json(f"{CAMARA}/{item['id']}").get("dados", {})
    return detalhe.get("ementaDetalhada", ""), detalhe.get("urlInteiroTeor", "")

def criar_alerta(casa, identificacao, temas, ementa, link):

    token = os.environ.get("GITHUB_TOKEN")
    repositorio = os.environ.get("GITHUB_REPOSITORY")

    if not token or not repositorio:
        raise RuntimeError(
            "Credenciais do GitHub não disponíveis"
        )

    api = f"https://api.github.com/repos/{repositorio}/issues"

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    titulo = f"[ALERTA LEGISLATIVO] {casa} - {identificacao}"

    # Verifica todas as Issues, abertas ou fechadas.
    pagina = 1

    while True:
        resposta = requests.get(
            api,
            headers=headers,
            params={
                "state": "all",
                "per_page": 100,
                "page": pagina
            },
            timeout=30
        )

        resposta.raise_for_status()

        registros = resposta.json()

        for registro in registros:
            if "pull_request" not in registro:
                if registro.get("title") == titulo:
                    print(f"Alerta já registrado: {identificacao}")
                    return

        if len(registros) < 100:
            break

        pagina += 1

    corpo = f"""
## Nova proposição potencialmente relevante

**Casa legislativa:** {casa}

**Proposição:** {identificacao}

**Medidas identificadas:**
{chr(10).join("- " + tema for tema in temas)}

**Ementa:**
{ementa}

**Fonte oficial:**
{link}

**Observação:** identificação temática preliminar,
sujeita à conferência do inteiro teor.
"""

    resposta = requests.post(
        api,
        headers=headers,
        json={
            "title": titulo,
            "body": corpo
        },
        timeout=30
    )

    resposta.raise_for_status()

    print(f"ALERTA CRIADO: {identificacao}")

def exibir(casa, identificacao, ementa, temas, link, inteiro_teor=""):
    print(f"CANDIDATO | {casa} | {identificacao} | {', '.join(temas)}")
    print(f"Ementa: {ementa}")
    print(f"Fonte: {link}")
    if inteiro_teor:
        print(f"Inteiro teor (endereço, não analisado): {inteiro_teor}")
    print("Classificação: preliminar; exige conferência humana")
   
    criar_alerta(
        casa=casa,
        identificacao=identificacao,
        temas=temas,
        ementa=ementa,
        link=link
    )

def executar():

    print("Iniciando monitoramento legislativo")

    controle = carregar_controle()

    controle.setdefault("camara", {})
    controle.setdefault("senado", {})

    hoje = date.today().isoformat()

    if hoje < INICIO:
        raise RuntimeError(
            "Data atual anterior ao inicio do monitoramento"
        )

    total_examinadas = 0
    total_candidatas = 0
    # Limite temporario para teste
    LIMITE_TESTE = 5
    total_processadas_teste = 0

 

    # CAMARA DOS DEPUTADOS

    for tipo in ("PEC", "PL", "PLP"):

        print(f"\nConsultando Camara - {tipo}")

        quantidade = 0

        for item in camara(tipo):

            quantidade += 1

            data_apresentacao = (
                item.get("dataApresentacao") or ""
            )[:10]

            if not data_apresentacao:
                print("Proposicao sem data. Ignorada.")
                continue

            if not (INICIO <= data_apresentacao <= hoje):
                continue

            identificador = str(item["id"])

            if identificador in controle["camara"]:
                continue

            if total_processadas_teste >= LIMITE_TESTE:
                break

            total_processadas_teste += 1

            ementa = item.get("ementa") or ""

            print(
                f"Examinando {tipo} "
                f"{item.get('numero')}/{item.get('ano')}"
            )

            # Recupera os detalhes da proposicao

            detalhe, url_teor = detalhes_camara(item)

            texto_analise = ementa + " " + (detalhe or "")

            # Analisa o inteiro teor quando disponivel

            if url_teor:

                texto_pdf = extrair_texto_pdf(url_teor)

                if not texto_pdf:

                    print(
                        "Texto integral nao extraido. "
                        "Proposicao sera reexaminada."
                    )

                    continue

                texto_normativo = separar_texto_normativo(
                    texto_pdf
                )

                if not texto_normativo.strip():

                    print(
                        "Texto normativo vazio. "
                        "Proposicao sera reexaminada."
                    )

                    continue

                texto_analise = texto_normativo

            else:

                print(
                    "Inteiro teor indisponivel. "
                    "Proposicao sera reexaminada."
                )

                continue

            # Identifica medidas por trechos

            resultados = analisar_por_trechos(
                texto_analise,
                tipo
            )

            temas = sorted(resultados.keys())

            if temas:

                identificacao = (
                    f"{tipo} "
                    f"{item.get('numero')}/{item.get('ano')}"
                )

                print(
                    f"CANDIDATO | Camara | {identificacao}"
                )

                for tema, trechos in resultados.items():

                    print(f"Medida identificada: {tema}")

                    if trechos:
                        print(
                            f"Trecho: {trechos[0][:300]}"
                        )

                exibir(
                    "Câmara",
                    identificacao,
                    ementa,
                    temas,
                    item.get("uri", ""),
                    url_teor
                )

                total_candidatas += 1

            # Registra somente apos processamento completo

            controle["camara"][identificador] = {
                "proposicao": (
                    f"{tipo} "
                    f"{item.get('numero')}/{item.get('ano')}"
                ),
                "data_exame": hoje,
                "temas": temas
            }

            total_examinadas += 1

        print(
            f"Camara {tipo}: "
            f"{quantidade} registros consultados"
        )

    # SENADO FEDERAL
    # Mantem a consulta atual.
    # O controle persistente sera integrado depois.

    print("\nConsultando Senado Federal")

    registros = senado()

    print(
        f"Senado: {len(registros)} registros no periodo"
    )

    for item in registros:

        identificacao = item.get("identificacao", "")

        tipo = identificacao.split(" ", 1)[0]

        if tipo not in ("PEC", "PL", "PLP"):
            continue

        ementa = item.get("ementa") or ""

        temas = identificar(ementa, tipo)

        if temas:

            exibir(
                "Senado",
                identificacao,
                ementa,
                temas,
                f"{SENADO}/{item.get('id', '')}"
            )

            total_candidatas += 1

    # SALVA O HISTORICO

    salvar_controle(controle)

    print("\nMonitoramento concluido")

    print(
        f"Novas proposicoes examinadas: "
        f"{total_examinadas}"
    )

    print(
        f"Candidatos tematicos: "
        f"{total_candidatas}"
    )

if __name__ == "__main__":
    executar()
