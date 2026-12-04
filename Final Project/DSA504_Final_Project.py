# ==========================================
# DSA 504: FINAL PROJECT
# Topic: NYC Traffic Crash Patterns & Borough Severity
# ==========================================

# ==========================================
# 1. CLEARLY STATED QUESTION:
# ==========================================

# "Across the five NYC boroughs in the analyzed crash dataset subset, which borough
# records the highest total volume of motor vehicle crashes, and how do total crashes
# and total persons injured compare across boroughs?"

import glob
import os
import sqlite3
import geopandas as gpd
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

# Set plotting style
sns.set_theme(style="whitegrid")
plt.rcParams["figure.figsize"] = (10, 6)

# ==========================================
# 2. DATA SOURCE DOCUMENTATION & INGESTION
# ==========================================
# Data Source: NYC Open Data - "Motor Vehicle Collisions - Crashes"
# Download Link / Portal: https://data.cityofnewyork.us/Public-Safety/Motor-Vehicle-Collisions-Crashes/h9gi-nx95
# Description of Key Columns Used:
#   - BOROUGH: The New York City borough where the collision occurred (Manhattan, Brooklyn, Queens, Bronx, Staten Island).
#   - NUMBER OF PERSONS INJURED: The count of individuals who sustained injuries in the collision.

# Obtain the exact directory where this script is saved to ensure reliable file loading
script_dir = os.path.dirname(os.path.abspath(__file__))

print("Locating local crash dataset...")
# Search for the CSV file in the script's directory
matching_files = glob.glob(
    os.path.join(script_dir, "Motor_Vehicle_Collisions*.csv")
)

if not matching_files:
    raise FileNotFoundError(f"No matching CSV file found in: {script_dir}")

file_path = matching_files[0]
print(f"Found file: {file_path}. Loading subset...")

# Setting nrows=50000 loads a fast, manageable slice while keeping all columns intact
df = pd.read_csv(file_path, nrows=50000, low_memory=False)
print(f"Dataset successfully loaded! Shape: {df.shape}")
df.head(3)

# ==========================================
# 3. DATA CLEANING & HYGIENE
# ==========================================

print("Cleaning dataset...")

# Remove exact duplicate rows so repeated records do not inflate crash or injury counts
rows_before_dedup = len(df)
df = df.drop_duplicates()
print(f"Removed {rows_before_dedup - len(df)} duplicate rows.")

# Drop rows where BOROUGH is missing because borough-level comparison requires a valid borough
df = df.dropna(subset=["BOROUGH"])

# Standardize borough names to title case so formatting differences do not split groups
df["BOROUGH"] = df["BOROUGH"].str.title()

# Fill missing injury counts with 0 so numeric aggregations do not ignore missing entries unexpectedly
injury_cols = [
    "NUMBER OF PERSONS INJURED",
    "NUMBER OF PERSONS KILLED",
    "NUMBER OF PEDESTRIANS INJURED",
    "NUMBER OF CYCLISTS INJURED",
    "NUMBER OF MOTORISTS INJURED",
]
for col in injury_cols:
    if col in df.columns:
        df[col] = df[col].fillna(0)

# Parse crash date safely for time-series visualization
if "CRASH DATE" in df.columns:
    df["CRASH_DT"] = pd.to_datetime(df["CRASH DATE"], errors="coerce")
    df["YEAR_MONTH"] = df["CRASH_DT"].dt.to_period("M").astype(str)

print(f"Cleaned dataset shape: {df.shape}")

# ==========================================
# 4. SQLITE DATABASE INTEGRATION
# ==========================================

print("Loading data into SQLite database...")

# Connect to a local file database ('nyc_crashes.db')
db_path = os.path.join(script_dir, "nyc_crashes.db")
conn = sqlite3.connect(db_path)

# Write the DataFrame to a SQL table named 'crashes'
df.to_sql("crashes", conn, if_exists="replace", index=False)

print("Data successfully loaded into SQLite table 'crashes'!")

# Reload cleaned table from SQLite for consistency with SQL workflow
crashes_df = pd.read_sql("SELECT * FROM crashes", conn)

# ==========================================
# 5. SQL ANALYSIS & VISUALIZATION
# ==========================================

print("Running SQL query for borough crash volume...")

query = """
    SELECT BOROUGH, COUNT(*) AS Total_Crashes, 
           SUM("NUMBER OF PERSONS INJURED") AS Total_Injured
    FROM crashes
    GROUP BY BOROUGH
    ORDER BY Total_Crashes DESC;
"""

borough_summary = pd.read_sql(query, conn)
print(borough_summary)

# ------------------------------------------
# Chart 1: Total Crashes by Borough
# ------------------------------------------
print("Generating Chart 1: Total Crashes by Borough...")
plt.figure(figsize=(10, 6))
sns.barplot(
    data=borough_summary,
    x="BOROUGH",
    y="Total_Crashes",
    palette="Blues_r",
    hue="BOROUGH",
    legend=False,
)
plt.title(
    "Total Motor Vehicle Crashes by NYC Borough",
    fontsize=14,
    fontweight="bold",
)
plt.xlabel("Borough", fontsize=12)
plt.ylabel("Total Crashes (Sample Subset)", fontsize=12)
plt.xticks(rotation=45)
plt.tight_layout()

chart1_path = os.path.join(script_dir, "borough_crashes.png")
plt.savefig(chart1_path)
plt.show()

print(
    """
Chart 1 Interpretation:
- Brooklyn records the highest total volume of motor vehicle crashes among all NYC boroughs in the dataset sample, closely followed by Queens.
- Staten Island exhibits the lowest total crash volume by a wide margin, a pattern consistent with lower traffic and population exposure compared to the other four boroughs.
"""
)

# ------------------------------------------
# Chart 2: Total Injuries by Borough
# ------------------------------------------
print("Generating Chart 2: Total Injuries by Borough...")
plt.figure(figsize=(10, 6))
sns.barplot(
    data=borough_summary,
    x="BOROUGH",
    y="Total_Injured",
    palette="Reds_r",
    hue="BOROUGH",
    legend=False,
)
plt.title(
    "Total Persons Injured in Motor Vehicle Crashes by NYC Borough",
    fontsize=14,
    fontweight="bold",
)
plt.xlabel("Borough", fontsize=12)
plt.ylabel("Total Persons Injured (Sample Subset)", fontsize=12)
plt.xticks(rotation=45)
plt.tight_layout()

chart2_path = os.path.join(script_dir, "borough_injuries.png")
plt.savefig(chart2_path)
plt.show()

print(
    """
Chart 2 Interpretation:
- Brooklyn and Queens record the highest total numbers of injuries, directly mirroring their ranking in total crash volume.
- This demonstrates a direct relationship between overall collision frequency and injury counts across the boroughs.
"""
)

# ------------------------------------------
# Chart 3: Choropleth Map (Crashes by NYC Borough)
# ------------------------------------------
borough_counts = (
    crashes_df.groupby("BOROUGH", as_index=False)
    .size()
    .rename(columns={"size": "Total_Crashes"})
)

geojson_files = glob.glob(os.path.join(script_dir, "*borough*.geojson")) + glob.glob(
    os.path.join(script_dir, "*borough*.shp")
)

if geojson_files:
    nyc_geo = gpd.read_file(geojson_files[0])
    boro_col = "boro_name" if "boro_name" in nyc_geo.columns else nyc_geo.columns[0]
    nyc_geo["BOROUGH"] = nyc_geo[boro_col].astype(str).str.title()
    nyc_merged = nyc_geo.merge(borough_counts, on="BOROUGH", how="left")
    nyc_merged["Total_Crashes"] = nyc_merged["Total_Crashes"].fillna(0)

    fig, ax = plt.subplots(figsize=(10, 8))
    nyc_merged.plot(
        column="Total_Crashes",
        cmap="Blues",
        linewidth=0.8,
        edgecolor="black",
        legend=True,
        ax=ax,
    )
    ax.set_title("Choropleth Map: Motor Vehicle Crashes by NYC Borough", fontsize=14, fontweight="bold")
    ax.axis("off")
    plt.tight_layout()
    plt.savefig(os.path.join(script_dir, "choropleth_crashes.png"))
    plt.close()
else:
    print("Skipped Choropleth Map: place a NYC boroughs .geojson or .shp file in script_dir.")

# ------------------------------------------
# Chart 4: Heatmap (Borough vs. Injury Breakdown)
# ------------------------------------------
heatmap_cols = [
    c for c in [
        "NUMBER OF PEDESTRIANS INJURED",
        "NUMBER OF CYCLISTS INJURED",
        "NUMBER OF MOTORISTS INJURED",
        "NUMBER OF PERSONS KILLED",
    ]
    if c in crashes_df.columns
]

if heatmap_cols:
    heatmap_data = crashes_df.groupby("BOROUGH")[heatmap_cols].sum()
    plt.figure(figsize=(10, 6))
    sns.heatmap(heatmap_data, annot=True, fmt=".0f", cmap="YlOrRd")
    plt.title("Heatmap: Injury & Fatality Counts by Borough", fontsize=14, fontweight="bold")
    plt.xlabel("Severity / Road User Category", fontsize=12)
    plt.ylabel("Borough", fontsize=12)
    plt.tight_layout()
    plt.savefig(os.path.join(script_dir, "heatmap_borough_injuries.png"))
    plt.close()

# ------------------------------------------
# Chart 5: Horizontal Stacked Bar Chart (Injured by Road User Type)
# ------------------------------------------
stacked_cols = [
    c for c in [
        "NUMBER OF PEDESTRIANS INJURED",
        "NUMBER OF CYCLISTS INJURED",
        "NUMBER OF MOTORISTS INJURED",
    ]
    if c in crashes_df.columns
]

if stacked_cols:
    stacked_data = (
        crashes_df.groupby("BOROUGH")[stacked_cols]
        .sum()
        .assign(Total=lambda d: d.sum(axis=1))
        .sort_values("Total", ascending=True)
        .drop(columns="Total")
    )
    ax = stacked_data.plot(kind="barh", stacked=True, figsize=(10, 6), colormap="Set2")
    ax.set_title("Injured Persons by Road User Type Across Boroughs", fontsize=14, fontweight="bold")
    ax.set_xlabel("Total Persons Injured", fontsize=12)
    ax.set_ylabel("Borough", fontsize=12)
    plt.tight_layout()
    plt.savefig(os.path.join(script_dir, "stacked_bar_injury_types.png"))
    plt.close()

# ------------------------------------------
# Chart 6: Line Chart (Crashes Over Time by Borough)
# ------------------------------------------
if "CRASH DATE" in crashes_df.columns:
    crashes_df["YEAR_MONTH"] = pd.to_datetime(crashes_df["CRASH DATE"], errors="coerce").dt.to_period("M").astype(str)
    trend_data = (
        crashes_df.dropna(subset=["YEAR_MONTH"])
        .groupby(["YEAR_MONTH", "BOROUGH"])
        .size()
        .unstack(fill_value=0)
        .sort_index()
    )
    if not trend_data.empty:
        ax = trend_data.plot(kind="line", marker="o", figsize=(12, 6))
        ax.set_title("Monthly Motor Vehicle Crash Trend by Borough", fontsize=14, fontweight="bold")
        ax.set_xlabel("Year-Month", fontsize=12)
        ax.set_ylabel("Total Crashes", fontsize=12)
        plt.xticks(rotation=45)
        plt.tight_layout()
        plt.savefig(os.path.join(script_dir, "line_crashes_over_time.png"))
        plt.close()

# Close database connection
conn.close()

# ==========================================
# 6. AI-USE DISCLOSURE & REFLECTION
# ==========================================
print(
    """
AI-Use Disclosure:
- Artificial Intelligence (Gemini) was consulted as an assistive technical co-pilot 
  to structure the Pandas data cleaning pipeline, optimize SQLite aggregation syntax, 
  and refine Matplotlib/Seaborn visualization parameters.
- Rigorous Verification: All generated logic, query outputs, and visual plots were 
  manually reviewed, tested, executed, and interpreted by the author to ensure 
  technical precision and domain validity.

Written Reflection:
- Key Analytical Choice & Limitation: Using nrows=50000 and dropping rows with missing
  BOROUGH values keeps execution fast and focuses strictly on borough comparisons,
  but it means the totals reflect a subset of the full NYC crash dataset rather than
  all historical records or crashes lacking borough labels.
"""
)