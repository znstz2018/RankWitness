def evaluate(df):
    if df["score"].isna().any():
        valid = df.dropna(subset=["score"])
        return valid.groupby("model")["score"].mean()
    return df.groupby("model")["score"].mean()
