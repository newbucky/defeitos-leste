# app.py
import os, io, zipfile, math, json
from datetime import datetime
import streamlit as st
import pandas as pd
import folium
from streamlit_folium import st_folium
from folium.plugins import LocateControl

st.set_page_config(page_title="Defeitos Leste - Mapa", layout="wide")
DATA_DIR = "data"
PHOTOS_DIR = os.path.join(DATA_DIR, "photos")
CSV_PATH = os.path.join(DATA_DIR, "estruturas.csv")
META_PATH = os.path.join(DATA_DIR, "meta.json")
os.makedirs(PHOTOS_DIR, exist_ok=True)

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

def read_meta():
    return json.load(open(META_PATH)) if os.path.exists(META_PATH) else None

def parse_uploaded_csv(uploaded_file):
    df = pd.read_csv(uploaded_file, sep=';', dtype=str)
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

def zip_photos():
    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(PHOTOS_DIR):
            for f in files:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, PHOTOS_DIR)
                zf.write(full, arcname=rel)
    mem_zip.seek(0)
    return mem_zip

if "df" not in st.session_state:
    df_local = read_local_csv()
    st.session_state.df = df_local if df_local is not None else \
        pd.DataFrame(columns=["csi","latitude","longitude"])
if "fechamentos" not in st.session_state:
    st.session_state.fechamentos = []

meta = read_meta()
if meta:
    st.caption(f"CSV ativo (global): **{meta['last_update']}** — origem: {meta.get('label','')}")

st.markdown("### Mapa de estruturas próximas (raio: 500 m)")

if not st.session_state.df.empty:
    center = [st.session_state.df["latitude"].astype(float).mean(),
              st.session_state.df["longitude"].astype(float).mean()]
else:
    center = [-4.6515, -37.4755]

m = folium.Map(location=center, zoom_start=14, control_scale=True)
LocateControl(auto_start=True, keepCurrentZoomLevel=True).add_to(m)

for _, r in st.session_state.df.iterrows():
    payload = {"csi": str(r["csi"]) }
    folium.Marker(
        [float(r["latitude"]), float(r["longitude"])],
        tooltip=f"ESTRUTURA: {r['csi']}",
        popup=json.dumps(payload),
        icon=folium.Icon(color="blue", icon="wrench", prefix="fa")
    ).add_to(m)

st_data = st_folium(m, height=650, use_container_width=True)

user_loc = None
if st_data and st_data.get("center"):
    c = st_data["center"]
    user_loc = (c["lat"], c["lng"])

clicked_payload = None
if user_loc:
    lat_u, lon_u = user_loc
    def near500(row):
        return haversine_m(lat_u, lon_u, float(row["latitude"]), float(row["longitude"])) <= 500
    df_close = st.session_state.df[st.session_state.df.apply(near500, axis=1)].copy()

    m2 = folium.Map(location=[lat_u, lon_u], zoom_start=17, control_scale=True)
    LocateControl(auto_start=False, keepCurrentZoomLevel=True).add_to(m2)
    folium.Circle([lat_u, lon_u], radius=500, color="#FF8800", fill=True, fill_opacity=0.1, popup="Raio 500 m").add_to(m2)
    folium.Marker([lat_u, lon_u], tooltip="Você está aqui", icon=folium.Icon(color="green", icon="user", prefix="fa")).add_to(m2)

    for _, r in df_close.iterrows():
        payload = {"csi": str(r["csi"]) }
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
                st.markdown("---")
                st.markdown("**Fechar ocorrência (com foto):**")
                up = st.file_uploader("Envie uma foto (JPG/PNG)", type=["jpg","jpeg","png"], key=f"foto_{row['csi']}")
                if up:
                    dest_dir = os.path.join(PHOTOS_DIR, str(row['csi']))
                    os.makedirs(dest_dir, exist_ok=True)
                    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
                    ext = os.path.splitext(up.name)[1].lower()
                    fname = f"{row['csi']}_{ts}{ext}"
                    with open(os.path.join(dest_dir, fname), "wb") as f:
                        f.write(up.getbuffer())
                    st.session_state.fechamentos.append({
                        "csi": row["csi"], "timestamp": ts,
                        "defeito": row.get("defeito",""),
                        "criticidade": row.get("criticidade",""),
                        "foto": os.path.join(str(row["csi"]), fname),
                        "lat": row["latitude"], "lon": row["longitude"],
                    })
                    st.success("Fechamento registrado com foto.")

bar = """
<style>
.bottom-bar { position: fixed; left:0; right:0; bottom:0;
  background: rgba(255,255,255,0.95); border-top: 1px solid #ddd;
  padding: 10px 16px; z-index: 1000; }
</style>
<div class='bottom-bar'><span style='font-weight:600;'>Importar/Exportar:</span></div>
"""
st.markdown(bar, unsafe_allow_html=True)

c1, c2, c3 = st.columns([2,1,1])
with c1:
    up_csv = st.file_uploader("Importar CSV (substitui o atual para todos)", type=["csv"], key="csv_uploader")
    if up_csv:
        try:
            df_new = parse_uploaded_csv(up_csv)
            write_local_csv(df_new, meta_label="upload do usuário")
            st.session_state.df = df_new
            st.success("CSV importado e aplicado globalmente.")
            st.experimental_rerun()
        except Exception as e:
            st.error(f"Erro no CSV: {e}")

with c2:
    df_rel = (pd.DataFrame(st.session_state.fechamentos)
              if st.session_state.fechamentos else
              pd.DataFrame(columns=["csi","timestamp","defeito","criticidade","foto","lat","lon"]))
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine="openpyxl") as w:
        df_rel.to_excel(w, index=False, sheet_name="Fechamentos")
    bio.seek(0)
    st.download_button("Exportar relatório (Excel)", data=bio,
                       file_name=f"relatorio_fechamentos_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       use_container_width=True)

with c3:
    mem_zip = zip_photos()
    st.download_button("Baixar fotos (ZIP)", data=mem_zip,
                       file_name=f"fotos_{datetime.now().strftime('%Y%m%d_%H%M')}.zip",
                       mime="application/zip", use_container_width=True)

# OPCIONAL: DURÁVEL (S3) — ver README para instruções
