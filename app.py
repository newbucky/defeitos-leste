# app.py — Defeitos Leste (S3 + encoding fix)
import os, io, zipfile, math, json
from datetime import datetime
import streamlit as st
import pandas as pd
import folium
from streamlit_folium import st_folium
from folium.plugins import LocateControl
import boto3

# ------------- S3 helpers (durabilidade) -------------
def s3_enabled():
    try:
        return st.secrets.get('s3', {}).get('enabled', False)
    except Exception:
        return False

def s3_client():
    cfg = st.secrets['s3']
    return boto3.client(
        's3',
        aws_access_key_id=cfg.get('AWS_ACCESS_KEY_ID'),
        aws_secret_access_key=cfg.get('AWS_SECRET_ACCESS_KEY'),
        region_name=cfg.get('AWS_REGION')
    )

def s3_bucket_key():
    cfg = st.secrets['s3']
    return cfg['BUCKET'], cfg.get('KEY', 'defeitos_leste/estruturas.csv')

def download_from_s3_if_needed(csv_path, meta_path):
    if not s3_enabled() or os.path.exists(csv_path):
        return
    try:
        s3 = s3_client()
        bucket, key = s3_bucket_key()
        os.makedirs(os.path.dirname(csv_path), exist_ok=True)
        s3.download_file(bucket, key, csv_path)
        # meta opcional
        try:
            s3.download_file(bucket, key + '.meta.json', meta_path)
        except Exception:
            pass
    except Exception as e:
        st.warning(f'Não foi possível baixar CSV do S3: {e}')

def upload_to_s3(csv_path, meta_path):
    if not s3_enabled():
        return
    try:
        s3 = s3_client()
        bucket, key = s3_bucket_key()
        s3.upload_file(csv_path, bucket, key)
        if os.path.exists(meta_path):
            s3.upload_file(meta_path, bucket, key + '.meta.json')
    except Exception as e:
        st.warning(f'Não foi possível enviar CSV ao S3: {e}')

# ------------- App config/pastas -------------
st.set_page_config(page_title="Defeitos Leste - Mapa", layout="wide")
DATA_DIR = "data"
PHOTOS_DIR = os.path.join(DATA_DIR, "photos")
CSV_PATH = os.path.join(DATA_DIR, "estruturas.csv")
META_PATH = os.path.join(DATA_DIR, "meta.json")
os.makedirs(PHOTOS_DIR, exist_ok=True)

# baixa do S3 ao iniciar, se ainda não houver CSV local
download_from_s3_if_needed(CSV_PATH, META_PATH)

# ------------- Utilidades -------------
def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi/2)**2
         + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2)
    return 2*R*math.asin(math.sqrt(a))

def read_local_csv():
    if os.path.exists(CSV_PATH):
        return pd.read_csv(CSV_PATH)
    return None

def write_local_csv(df, meta_label="upload do usuário"):
    df.to_csv(CSV_PATH, index=False)
    with open(META_PATH, "w") as f:
        json.dump({"last_update": datetime.now().isoformat(timespec="seconds"),
                   "label": meta_label}, f)
    # sincroniza no S3 (durável)
    upload_to_s3(CSV_PATH, META_PATH)

# --------- ★ Correção de ENCODING (multi‑tentativa) ★ ---------
def parse_uploaded_csv(uploaded_file):
    """
    Lê CSV (sep=';') tentando encodings comuns:
    UTF-8 → UTF-8-BOM → CP1252 → Latin-1.
    """
    encodings = ["utf-8", "utf-8-sig", "cp1252", "latin1"]
    for enc in encodings:
        try:
            uploaded_file.seek(0)
            df = pd.read_csv(uploaded_file, sep=';', dtype=str, encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        uploaded_file.seek(0)
        # último recurso: não quebra o app
        df = pd.read_csv(uploaded_file, sep=';', dtype=str,
                         encoding="latin1", encoding_errors="replace")

    # Normalização dos nomes e campos usados no card
    df.columns = [c.strip().upper() for c in df.columns]
    rename_map = {
        "ESTRUTURA": "csi",
        "DEFEITO": "defeito",
        "CRITICIDADE": "criticidade",
        "OBSERVACAO": "observacao",
        "INSTALACAO": "instalacao",
        "DATA_DETECCAO": "data_deteccao",
        "LATITUDE": "latitude",
        "LONGITUDE": "longitude",
        "QUANTIDADE": "quantidade",
    }
    df = df.rename(columns=rename_map)

    # Coordenadas
    for col in ["latitude", "longitude"]:
        if col in df.columns:
            df[col] = (df[col].astype(str)
                               .str.replace(",", ".", regex=False)
                               .str.extract(r"(-?\d+\.\d+)")
                               .astype(float))

    req = {"csi", "latitude", "longitude"}
    missing = req - set(df.columns)
    if missing:
        raise ValueError(f"CSV sem colunas obrigatórias: {missing}")
    df = df.dropna(subset=["latitude", "longitude"])
    return df

# ------------- Estado inicial -------------
if "df" not in st.session_state:
    df_local = read_local_csv()
    st.session_state.df = df_local if df_local is not None else \
        pd.DataFrame(columns=["csi","latitude","longitude"])
if "fechamentos" not in st.session_state:
    st.session_state.fechamentos = []

# ------------- Header/Meta -------------
meta = json.load(open(META_PATH)) if os.path.exists(META_PATH) else None
if meta:
    st.caption(f"CSV ativo (global): **{meta['last_update']}** — origem: {meta.get('label','')}")

st.markdown("### Mapa de estruturas próximas (raio: 500 m)")

# ------------- Mapa (HTTPS + geolocation) -------------
if not st.session_state.df.empty:
    center = [st.session_state.df["latitude"].astype(float).mean(),
              st.session_state.df["longitude"].astype(float).mean()]
else:
    center = [-4.6515, -37.4755]  # fallback

m = folium.Map(location=center, zoom_start=14, control_scale=True)
LocateControl(auto_start=True, keepCurrentZoomLevel=True).add_to(m)

for _, r in st.session_state.df.iterrows():
    payload = {"csi": str(r["csi"])}
    folium.Marker(
        [float(r["latitude"]), float(r["longitude"])],
        tooltip=f"ESTRUTURA: {r['csi']}",
        popup=json.dumps(payload),
        icon=folium.Icon(color="blue", icon="wrench", prefix="fa")
    ).add_to(m)

st_data = st_folium(m, height=650, use_container_width=True)

user_loc = None
if st_data and st_data.get("center"):
    c = st_data["center"]; user_loc = (c["lat"], c["lng"])

clicked_payload = None
if user_loc:
    lat_u, lon_u = user_loc
    def near500(row):
        return haversine_m(lat_u, lon_u, float(row["latitude"]), float(row["longitude"])) <= 500
    df_close = st.session_state.df[st.session_state.df.apply(near500, axis=1)].copy()

    m2 = folium.Map(location=[lat_u, lon_u], zoom_start=17, control_scale=True)
    LocateControl(auto_start=False, keepCurrentZoomLevel=True).add_to(m2)
    folium.Circle([lat_u, lon_u], radius=500, color="#FF8800",
                  fill=True, fill_opacity=0.1, popup="Raio 500 m").add_to(m2)
    folium.Marker([lat_u, lon_u], tooltip="Você está aqui",
                  icon=folium.Icon(color="green", icon="user", prefix="fa")).add_to(m2)

    for _, r in df_close.iterrows():
        payload = {"csi": str(r["csi"])}
        folium.Marker(
            [float(r["latitude"]), float(r["longitude"])],
            tooltip=f"ESTRUTURA: {r['csi']}",
            popup=json.dumps(payload),
            icon=folium.Icon(color="red", icon="info-sign")
        ).add_to(m2)

    st_data2 = st_folium(m2, height=650, use_container_width=True, key="mapa_filtrado")
    clicked_payload = st_data2.get("last_object_clicked_popup")
else:
    clicked_payload = st_data.get("last_object_clicked_popup") if st_data else None

# ------------- Card da estrutura -------------
if clicked_payload:
    try:
        payload = json.loads(clicked_payload)
    except Exception:
        payload = {}
    csi_clicked = payload.get("csi")
    if csi_clicked:
        sel = st.session_state.df[st.session_state.df["csi"].astype(str) == str(csi_clicked)]
        if not sel.empty:
            row = sel.iloc[0]
            with st.container(border=True):
                st.subheader(f"ESTRUTURA {row['csi']}")
                left, right = st.columns(2)
                with left:
                    st.markdown(f"**DEFEITO:** {row.get('defeito','')}")
                    st.markdown(f"**CRITICIDADE:** {row.get('criticidade','')}")
                    st.markdown(f"**QUANTIDADE:** {row.get('quantidade','')}")
                    st.markdown(f"**INSTALACAO:** {row.get('instalacao','')}")
                with right:
                    st.markdown(f"**DATA_DETECCAO:** {row.get('data_deteccao','')}")
                    st.markdown(f"**OBSERVACAO:** {row.get('observacao','')}")
                    st.markdown(f"**LAT/LON:** {row['latitude']}, {row['longitude']}")
                st.markdown("---
