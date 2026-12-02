# Dambuster retirement review

**Status, 2026-12-02:** Proposed. Dambuster remains live. The homelab repository and its Argo Applications contain no Dambuster deployment. Helm listed no release in the namespace. The original deployment pipeline remains unidentified and could recreate resources.

## Proposed first stage

In namespace `dambuster-dev`, retire these objects after approval:

| Kind | Name | Effect |
| --- | --- | --- |
| IngressRoute (traefik.io) | dambuster-ingress | Removes the application route to dambuster-nginx. |
| IngressRoute (traefik.io) | dambuster-ingress-http-redirect | Removes the corresponding HTTP redirect. |
| Certificate (cert-manager.io) | dambuster-dambuster-certificate | Stops issuance for this certificate. |

The application route was the only observed consumer of the certificate target among namespace Ingresses, Traefik HTTP/TCP routes and workloads. Neither route nor the Certificate has an owner reference. cert-manager manages certificate status and dependent resources. Normal garbage collection can remove its CertificateRequest, Order, Challenge and solver resources. Allow the Challenge finalizer to complete.

Record the approval, execution time, and post-removal observations here. Verify the three objects disappear, the ACME solver cleans up, and the objects stay absent through the next known deployment cycle once that pipeline has been identified.

## Storage and scope

Retain the namespace, workloads, PostgreSQL StatefulSet, all six PVCs and their PVs. Four bound volumes use the Delete reclaim policy. The PostgreSQL bound volume uses Retain and the second PostgreSQL claim is pending. Leave DNS, TLS Secrets, shared issuers, middleware and cluster services untouched. This first stage withdraws ingress and issuance only.
