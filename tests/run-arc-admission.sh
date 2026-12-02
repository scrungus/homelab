#!/usr/bin/env bash
# Requires helm, python3, openssl and standalone envtest 1.31 binaries. No kubelet or Job controller.
set -eu
umask 077
repo=$(git rev-parse --show-toplevel)
: "${ENVTEST_BIN:?set ENVTEST_BIN to the absolute path of envtest 1.31 binaries}"
case "${1:-gpu}" in
  gpu) auth=AlwaysAllow; suite=arc_admission.py ;;
  developer) auth=RBAC; suite=arc_developer.py ;;
  *) exit 2 ;;
esac
dir=$(mktemp -d)
cd "$dir"
trap 'kill ${apipid:-} ${etcdpid:-} 2>/dev/null || true; wait || true; rm -rf "$dir"' EXIT
openssl req -x509 -newkey rsa:2048 -nodes -keyout key -out cert -days 1 -subj /CN=arc-test/O=system:masters >/dev/null 2>&1
"$ENVTEST_BIN/etcd" --data-dir=data --listen-client-urls=http://127.0.0.1:29379 --advertise-client-urls=http://127.0.0.1:29379 --listen-peer-urls=http://127.0.0.1:29380 >etcd.log 2>&1 &
etcdpid=$!
"$ENVTEST_BIN/kube-apiserver" --bind-address=127.0.0.1 --advertise-address=127.0.0.1 --secure-port=29443 --cert-dir="$dir" --etcd-servers=http://127.0.0.1:29379 --authorization-mode="$auth" --anonymous-auth=false --client-ca-file=cert --service-account-issuer=https://example.invalid --service-account-key-file=key --service-account-signing-key-file=key --service-cluster-ip-range=10.99.0.0/24 >api.log 2>&1 &
apipid=$!
export PATH="$ENVTEST_BIN:$PATH"
export KUBECONFIG="$dir/config"
for i in $(seq 1 30); do test ! -f apiserver.crt || break; sleep 0.2; done
kubectl config set-cluster fixture --server=https://127.0.0.1:29443 --certificate-authority="$dir/apiserver.crt" >/dev/null
kubectl config set-credentials fixture --client-certificate="$dir/cert" --client-key="$dir/key" >/dev/null
kubectl config set-context fixture --cluster=fixture --user=fixture >/dev/null
kubectl config use-context fixture >/dev/null
for i in $(seq 1 30); do kubectl get --raw=/readyz >/dev/null 2>&1 && break; sleep 0.3; done
kill -0 "$apipid"
kill -0 "$etcdpid"
kubectl get --raw=/readyz || { tail -8 api.log; exit 1; }
cd "$repo"
python3 "tests/$suite" --disposable-cluster
