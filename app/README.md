# app/ — interface (à construire)

Emplacement prévu pour l'interface Streamlit du cahier des charges (`docs/specs_ihm.md`).

Principe : l'interface **ne calcule rien elle-même**. Elle appelle les fonctions du moteur :

```python
from dynproject.chargement import charger_etoile
from dynproject import indicateurs

etoile = charger_etoile()
serie, bandes = indicateurs.serie_hebdo_produit(etoile, "PARA0013", nb=52)
detail, texte, codes = indicateurs.ventes_par_periode(etoile, "mois", 12)
```

À ajouter le moment venu : `streamlit` et `plotly` dans `requirements.txt`, puis `app/streamlit_app.py`
(lancement : `streamlit run app/streamlit_app.py`).
