
import pandas as pd

file_path = r"data/raw/flood_events/Groundsource/groundsource_2026.parquet"

# Read the Parquet dataset
df = pd.read_parquet(file_path)

# Display first 10 records
print(df.head(10))

# Display column names
print("\nDataset Columns:")
print(df.columns.tolist())

# Display dataset dimensions
print("\nDataset Shape:")
print(df.shape)

# Display data types
print("\nData Types:")
print(df.dtypes)
