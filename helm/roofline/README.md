# Roofline gateway

Routes `https://roofline.mama.lab` to the independent Roofline app on TrueNAS
at `100.95.146.90:3003`. The application, SQLite notebook and worker are managed
by `scrungus/mamas-cloud`; no application data is stored in this namespace.

DNS is declared in `helm/coredns-config/templates/configmap.yaml`, and the
internal-CA certificate in `helm/cert-manager/templates/certificates/roofline.yaml`.
