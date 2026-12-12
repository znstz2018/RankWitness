def evaluate(df):
    costs = df.assign(score=100 - df["score"])
    return costs.groupby("model")["score"].mean()
