def completed(rows):
    return rows[rows["status"] == "ok"]


def evaluate(df):
    valid = completed(df)
    return valid.groupby("model")["score"].mean()
