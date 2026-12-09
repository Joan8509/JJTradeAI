"""Explicit current activation status. No vault, broker or execution imports."""
import streamlit as st


def render_real_activation_status():
    with st.expander('Activación de compras y ventas reales',key='real_activation_details'):
        st.caption('El estado operativo actualizado aparece arriba, junto a la conexión de Schwab.')
        st.write('Parámetros solicitados: cantidades y objetivos del dashboard, con stop del 20%.')
        st.caption('La cola real usa el ejecutor supervisado en la VPS. Las compras exigen señal, contrato, cotización, previsualización y fondos válidos en ese momento.')
        st.write('El stop se gestiona desde la VPS al Bid disponible. El precio de ejecución y el porcentaje final dependen del mercado y del broker.')
        st.caption('«Activar preparación» pone las compañías bajo el radar. En «Cola real» puedes pausar, reactivar o quitar las que esperan.')
