def evaluate(df):
    return df.groupby("model")["score"].median()
