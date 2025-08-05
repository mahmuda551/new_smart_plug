# dashboard.py (Merged: Supabase backend + Advanced Features + Real-time loop)

import streamlit as st
import pandas as pd
from supabase import create_client, Client
import time
import plotly.express as px
from datetime import datetime

# --- Page Configuration ---
st.set_page_config(page_title="Energy Dashboard", page_icon="⚡", layout="wide")
st.title("🔌 EnergyFlow Tracker & Control")

# --- Supabase Connection ---
@st.cache_resource
def get_supabase_client():
    """Connects to Supabase using credentials from st.secrets."""
    try:
        url = st.secrets["supabase"]["url"]
        key = st.secrets["supabase"]["key"] # Use the public 'anon' key
        return create_client(url, key)
    except Exception as e:
        st.error(f"Could not connect to Supabase. Check your secrets.toml file. Error: {e}")
        st.stop()

supabase = get_supabase_client()

# --- Device Control Buttons (from Supabase example) ---
st.sidebar.header("⚙️ Device Control")
col1, col2 = st.sidebar.columns(2)

if col1.button("🟢 Turn Plug ON"):
    try:
        supabase.table('commands').insert({"command": "ON"}).execute()
        st.sidebar.success("✅ 'Turn On' command sent!")
    except Exception as e:
        st.sidebar.error(f"Error: {e}")

if col2.button("🔴 Turn Plug OFF"):
    try:
        supabase.table('commands').insert({"command": "OFF"}).execute()
        st.sidebar.success("✅ 'Turn Off' command sent!")
    except Exception as e:
        st.sidebar.error(f"Error: {e}")

# --- Data Fetching ---
# @st.cache_data(ttl=60) # Cache data for 60 seconds to avoid too many requests
def fetch_data():
    """Fetches and processes data from the Supabase 'energy_log' table."""
    response = supabase.table('energy_log').select("*").order('timestamp', desc=True).limit(5000).execute()
    df = pd.DataFrame(response.data)

    if df.empty:
        return pd.DataFrame()

    df['timestamp'] = pd.to_datetime(df['timestamp'])
    
    # --- Prepare columns for filtering (from MongoDB script) ---
    df["date"] = df["timestamp"].dt.date
    df["month"] = df["timestamp"].dt.to_period("M").astype(str)
    df["year"] = df["timestamp"].dt.year
    df["week"] = df["timestamp"].dt.isocalendar().week
    return df

# --- Aggregated Summary Function (from MongoDB script, adapted for Supabase columns) ---
def get_aggregated_summary(df, period):
    if df.empty or 'power_w' not in df.columns:
        return None

    df = df.sort_values("timestamp")
    df['time_diff_hr'] = df['timestamp'].diff().dt.total_seconds() / 3600
    df['power_wh'] = df['power_w'] * df['time_diff_hr']

    if period == "Day": group_col = 'date'
    elif period == "Week": group_col = 'week'
    elif period == "Month": group_col = 'month'
    else: return None

    grouped = df.groupby(group_col).agg(
        total_energy_kwh=pd.NamedAgg(column='power_wh', aggfunc=lambda x: x.sum(skipna=True) / 1000),
        max_power_w=pd.NamedAgg(column='power_w', aggfunc='max'),
        min_power_w=pd.NamedAgg(column='power_w', aggfunc='min'),
        avg_current_ma=pd.NamedAgg(column='current_ma', aggfunc='mean')
    ).reset_index()

    return grouped

# --- Sidebar Filters (from MongoDB script) ---
st.sidebar.header("📊 Filter Data")
# We fetch a small sample of data just to set the date picker limits
initial_data = fetch_data()

if not initial_data.empty:
    min_date = min(initial_data["date"])
    max_date = max(initial_data["date"])
    start_date = st.sidebar.date_input("Start Date", value=min_date, min_value=min_date, max_value=max_date)
    end_date = st.sidebar.date_input("End Date", value=max_date, min_value=min_date, max_value=max_date)
    summary_period = st.sidebar.radio("Summary Period", options=["None", "Day", "Week", "Month"], index=0)
else:
    st.sidebar.warning("No data available to set filters.")
    # Set default values if no data
    start_date, end_date, summary_period = datetime.now().date(), datetime.now().date(), "None"

# --- Real-time Dashboard placeholder ---
placeholder = st.empty()

while True:
    with placeholder.container():
        # Fetch the latest data inside the loop
        data = fetch_data()

        if data.empty:
            st.warning("Waiting for data... Is the local collector script running?")
        else:
            # --- Apply filters from the sidebar ---
            mask = (data["date"] >= start_date) & (data["date"] <= end_date)
            filtered_data = data[mask].copy()

            if filtered_data.empty:
                st.warning("No data found for the selected date range.")
            else:
                # --- Latest Readings Display ---
                st.subheader("📊 Latest Metrics")
                latest = filtered_data.sort_values('timestamp').iloc[-1]
                m_col1, m_col2, m_col3 = st.columns(3)
                m_col1.metric("Power (W)", f"{latest['power_w']:.1f}")
                m_col2.metric("Voltage (V)", f"{latest['voltage_v']:.1f}")
                m_col3.metric("Current (mA)", f"{latest['current_ma']:.0f}")

                # --- Aggregated Summary or Real-time Chart Display ---
                if summary_period != "None":
                    summary_df = get_aggregated_summary(filtered_data, summary_period)
                    if summary_df is not None and not summary_df.empty:
                        st.subheader(f"📅 {summary_period}ly Aggregated Summary")
                        st.dataframe(summary_df.round(3))
                        
                        x_col = {'Day': 'date', 'Week': 'week', 'Month': 'month'}[summary_period]
                        fig = px.bar(summary_df, x=x_col, y='total_energy_kwh', title=f"Total Energy Used Per {summary_period}")
                        st.plotly_chart(fig, use_container_width=True)

                else: # --- Combined Real-time Chart (from MongoDB script) ---
                    st.subheader("📈 Combined Power, Voltage, and Current Over Time")
                    melted = pd.melt(filtered_data, id_vars=["timestamp"], value_vars=["power_w", "voltage_v", "current_ma"], var_name="Metric", value_name="Value")
                    fig_combined = px.line(melted, x="timestamp", y="Value", color="Metric", title="Live Sensor Readings")
                    st.plotly_chart(fig_combined, use_container_width=True)

                # --- Total Energy Calculation ---
                st.subheader("⚡ Total Energy Usage (kWh)")
                df_energy = filtered_data.sort_values("timestamp").copy()
                df_energy["time_diff_hr"] = df_energy["timestamp"].diff().dt.total_seconds() / 3600
                df_energy.dropna(subset=['time_diff_hr', 'power_w'], inplace=True)
                df_energy["power_wh"] = df_energy["power_w"] * df_energy["time_diff_hr"]
                total_energy_kwh = df_energy["power_wh"].sum() / 1000
                st.success(f"Total Energy Used: **{total_energy_kwh:.4f} kWh** (in selected date range)")

    # --- Loop control ---
    time.sleep(15)