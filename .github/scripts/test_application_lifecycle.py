"""Guard app-of-apps deletion boundaries, including the nested arr-stack."""

import unittest
from pathlib import Path

import yaml

APPS = Path(__file__).resolve().parents[2] / "apps"
PARENTS_AND_CONTROL_PLANE = {"argocd-apps", "argo-cd", "arr-stack"}
OWN_NAMESPACE = {"bento-pdf", "reloader", "vert"}
AUTO_PRUNE = OWN_NAMESPACE | {"blocky-ui", "homer-dashboard", "metrics-server"}


class ApplicationLifecycleTests(unittest.TestCase):
    def test_deletion_boundaries(self):
        paths = [*APPS.glob("*/main.yaml"), *APPS.glob("arr-stack/*/main-arr.yaml")]
        apps = [yaml.safe_load(path.read_text()) for path in paths]
        destinations = [app["spec"]["destination"].get("namespace") for app in apps]
        for app, namespace in zip(apps, destinations):
            meta = app["metadata"]
            name = meta["name"]
            with self.subTest(app=name):
                finalizers = meta.get("finalizers", [])
                if name in PARENTS_AND_CONTROL_PLANE:
                    for finalizer in finalizers:
                        self.assertFalse(finalizer.startswith("resources-finalizer.argocd.argoproj.io"))
                else:
                    self.assertIn("resources-finalizer.argocd.argoproj.io", finalizers)
                if name not in AUTO_PRUNE | {"argocd-apps", "argo-cd"}:
                    options = meta.get("annotations", {}).get("argocd.argoproj.io/sync-options", "")
                    self.assertIn("Prune=confirm", options.split(","))

                policy = app["spec"]["syncPolicy"]
                annotations = policy.get("managedNamespaceMetadata", {}).get("annotations", {})
                tracking = annotations.get("argocd.argoproj.io/tracking-id")
                if name in OWN_NAMESPACE:
                    self.assertEqual(namespace, name)
                    self.assertEqual(destinations.count(namespace), 1)
                    self.assertIn("CreateNamespace=true", policy["syncOptions"])
                    self.assertEqual(tracking, f"{name}:/Namespace:/{namespace}")
                else:
                    self.assertIsNone(tracking)
