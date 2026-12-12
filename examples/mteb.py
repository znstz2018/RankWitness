"""Mean (Subset) operation with normalized column names. See SOURCES.md."""


def evaluate(detailed_data):
    return detailed_data.groupby("model")["score"].mean()
