# Defeitos Leste — Mapa Simplificado

**Data:** 2025-09-08 14:11:34

- Abre direto no mapa com geolocalização do navegador (HTTPS) e estruturas em raio de 500 m.
- Card ao clicar + upload de foto para fechamento.
- Barra inferior: Importar CSV (compartilhado), Exportar Excel, Baixar fotos (ZIP).

## Rodar localmente
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Importar CSV
- Use o layout "DEFEITOS LESTE - 28.08.2025 - nova.csv" (separador `;`).
- Após o primeiro upload, o app salva em `data/estruturas.csv` e todos passam a ver o mesmo arquivo.

## Deploy no Streamlit Cloud
1. Suba este repositório para o GitHub.
2. Acesse https://share.streamlit.io → **New app** → selecione Owner/Repo/Branch → `app.py` → **Deploy**.
3. O app abre em HTTPS (requisito para geolocalização do navegador).

## Persistência durável (opcional)
- Para manter o CSV mesmo após reinícios/atualizações, configure um bucket S3 e sincronize `data/estruturas.csv`.
- Adicione credenciais em `.streamlit/secrets.toml` baseado em `.streamlit/secrets.example.toml`.
