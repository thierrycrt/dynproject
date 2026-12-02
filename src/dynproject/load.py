import pandas as pd

def charger(chemin):
    """  """
    df = pd.read_csv(chemin)
    return df.sort_values(["site", "categorie", "semaine"]).reset_index(drop=True)