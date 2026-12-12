def prepare(rows):
    unique = rows.drop_duplicates(subset=["model", "task"])
    return unique.fillna({"score": 0})


def evaluate(df):
    clean = prepare(df)
    return clean.groupby("model")["score"].mean()
