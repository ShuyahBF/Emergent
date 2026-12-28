"""Serveur de Pollen-i, logé dans le serveur SAWALI sous l'adresse /pollen-i (lot 644).

Il a sa propre base de données (variable POLLENI_MONGO_URL) et ne lit aucune donnée de SAWALI.
Ses modules s'importent entre eux en relatif pour ne jamais se mélanger avec ceux de SAWALI."""
