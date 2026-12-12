def evaluate(df):
    valid = df[df["score"] >= 50]
    return valid.groupby("model")["score"].mean()
