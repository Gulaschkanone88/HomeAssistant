# Home Assistant

Eigene Erweiterungen für Home Assistant.

`custom_components/aquarium_log/` ist die Integration Aquarium-Tagebuch (Installation über HACS).
`blueprints/` enthält Automations-Blueprints.
`vermoegen/` ist das Add-on Vermögen zur privaten Vermögensverwaltung. Installation: In Home Assistant unter
Einstellungen → Add-ons → Add-on-Store → ⋮ → Repositories die Adresse dieses Repositorys eintragen, danach erscheint
„Vermögen“ im Store. Beschreibung in `vermoegen/DOCS.md`.

## Versionen

Add-ons in diesem Repository zählen ihre Versionen als Jahr.Kalenderwoche.Laufnummer: ISO-Kalenderwoche ohne
führende Null, Laufnummer ab 0 je Woche, z. B. `2026.50.0`, `2026.50.1`, `2027.1.0`. Add-on (`config.yaml`),
mitgelieferte Integration (`manifest.json`) und der oberste Eintrag im CHANGELOG tragen dieselbe Version; ein Test prüft das.
