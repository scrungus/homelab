# NasDash private pilot

The single replica binds only its Pod loopback. From a workstation with authorized cluster access, run:

    kubectl -n nasdash port-forward --address 127.0.0.1 deploy/nasdash 2504:2504

Open http://127.0.0.1:2504. The upstream first-start screen requires the generated one-time setup code. Read the NasDash container's setup-code line privately using authorized Kubernetes logs, create the administrator account and keep the dashboard private. Do not forward logs or the code. Keep integrations unconfigured. There is no Service, DNS entry or Ingress. The application has no Kubernetes token, socket or host mounts. Pod ingress and egress are denied.

Release v0.4.5 is MIT licensed. The upstream GHCR multi-platform digest and amd64 image revision were checked against the tagged commit ae5b6ae898825a0ef0749707a2b8c8b60c6cd269. Application data and authentication state persist on the local-path PVC. It is node-local and is not backed up by this pilot.

For rollback, commit replicas: 0 first and verify zero Pods. Remove the Deployment and NetworkPolicy through GitOps, preserving the claim and namespace for recovery. Remove the Application after confirming workload cleanup. Deleting the PVC or namespace can destroy pilot data.
