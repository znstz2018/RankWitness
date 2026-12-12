"""MT-Bench single-judge average, reduced to its scoring operations. See SOURCES.md."""


def evaluate(df):
    df = df[df["score"] != -1]
    return df[["model", "score"]].groupby(["model"]).mean()
