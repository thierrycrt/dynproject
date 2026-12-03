# app/ — interface (à construire)

L'interface ne calcule rien : elle appelle les fonctions du moteur, exactement comme les scripts.

```python
from dynproject.chargement import charger_etoile
from dynproject.produit import fiche_produit
from dynproject.emplacement import fiche_emplacement
from dynproject.parc import performance_parc

etoile = charger_etoile()
fiche_produit(etoile, "PARA0013")      # dict : kpi, serie, bandes, diffusions, mois
fiche_emplacement(etoile, "TG10")      # dict : kpi, par_produit, semaines, diffusions
performance_parc(etoile, 52)           # dict : kpi, par_emplacement, mensuel
```
