"""GUI and cryptographic helpers for Py Browser software licenses.

The private signing key stays in the current user's application-data directory.
Distribute only the public key with software that validates these licenses.
"""
from __future__ import annotations

import base64
import csv
import json
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64u(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _canonical_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def create_key_pair(private_path: Path, public_path: Path) -> None:
    private_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.parent.mkdir(parents=True, exist_ok=True)
    private_key = Ed25519PrivateKey.generate()
    private_path.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public_path.write_bytes(
        private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    try:
        private_path.chmod(0o600)
    except OSError:
        pass


def load_private_key(path: Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("The signing key is not an Ed25519 private key.")
    return key


def load_public_key(path: Path) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(path.read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("The verification key is not an Ed25519 public key.")
    return key


def issue_license(
    private_key: Ed25519PrivateKey,
    customer: str,
    product: str,
    tier: str,
    expires: str | None,
    machine_id: str | None = None,
) -> str:
    payload = {
        "version": 1,
        "license_id": str(uuid.uuid4()),
        "customer": customer,
        "product": product,
        "tier": tier,
        "issued_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "expires": expires,
        "machine_id": machine_id or None,
    }
    encoded = _b64u(_canonical_json(payload))
    signature = private_key.sign(encoded.encode("ascii"))
    return encoded + "." + _b64u(signature)


def validate_license(
    token: str,
    public_key: Ed25519PublicKey,
    expected_product: str | None = None,
    expected_machine: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    try:
        parts = token.strip().split(".")
        if len(parts) != 2:
            return False, "Malformed license key.", None
        encoded, signature = parts
        public_key.verify(_unb64u(signature), encoded.encode("ascii"))
        payload = json.loads(_unb64u(encoded).decode("utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != 1:
            return False, "Unsupported license format.", None
        if expected_product and payload.get("product") != expected_product:
            return False, "License is for a different product.", payload
        expiry = payload.get("expires")
        if expiry and date.today() > date.fromisoformat(expiry):
            return False, f"License expired on {expiry}.", payload
        bound_machine = payload.get("machine_id")
        if bound_machine and bound_machine != expected_machine:
            return False, "License is bound to a different machine.", payload
        return True, "License is valid.", payload
    except InvalidSignature:
        return False, "Invalid signature; the license may have been changed.", None
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return False, "Invalid license data.", None


def _license_paths() -> tuple[Path, Path]:
    from PySide6.QtCore import QStandardPaths

    root = Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppDataLocation
    )) / "license-keys"
    return root / "license_private.pem", root / "license_public.pem"


class LicenseManagerDialog:
    """Factory wrapper that delays Qt widget imports until the dialog is opened."""

    @staticmethod
    def create(parent=None):
        from PySide6.QtCore import QDate
        from PySide6.QtWidgets import (
            QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog,
            QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
            QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout,
        )

        class _Dialog(QDialog):
            def __init__(self):
                super().__init__(parent)
                self.setWindowTitle("Py Browser — Software License Manager")
                self.resize(720, 620)
                self.private_path, self.public_path = _license_paths()
                self.private_path.parent.mkdir(parents=True, exist_ok=True)
                if not self.private_path.exists() and not self.public_path.exists():
                    create_key_pair(self.private_path, self.public_path)
                elif not self.private_path.exists() or not self.public_path.exists():
                    QMessageBox.critical(
                        self, "Signing keys unavailable",
                        "Only one signing-key file exists. Restore the matching key pair "
                        "from backup before issuing licenses."
                    )
                self.generated: list[str] = []

                layout = QVBoxLayout(self)
                notice = QLabel(
                    "Issue signed licenses for your own software. Keep the private "
                    "signing key secret; distribute only the public key."
                )
                notice.setWordWrap(True)
                layout.addWidget(notice)

                form = QFormLayout()
                self.customer = QLineEdit()
                self.customer.setPlaceholderText("Customer or organization")
                self.product = QLineEdit("Py Browser")
                self.tier = QComboBox()
                self.tier.addItems(["trial", "standard", "pro", "enterprise"])
                self.expiry = QDateEdit(QDate.currentDate().addMonths(12))
                self.expiry.setCalendarPopup(True)
                self.perpetual = QCheckBox("Never expires")
                self.machine = QLineEdit()
                self.machine.setPlaceholderText("Optional machine identifier")
                self.count = QSpinBox()
                self.count.setRange(1, 10000)
                self.count.setValue(1)
                form.addRow("Customer", self.customer)
                form.addRow("Product", self.product)
                form.addRow("License tier", self.tier)
                form.addRow("Expires", self.expiry)
                form.addRow("", self.perpetual)
                form.addRow("Machine ID (optional)", self.machine)
                form.addRow("Number of licenses", self.count)
                layout.addLayout(form)

                actions = QHBoxLayout()
                issue_button = QPushButton("Generate license(s)")
                validate_button = QPushButton("Validate pasted key")
                save_button = QPushButton("Export CSV")
                issue_button.clicked.connect(self.generate)
                validate_button.clicked.connect(self.validate)
                save_button.clicked.connect(self.export_csv)
                actions.addWidget(issue_button)
                actions.addWidget(validate_button)
                actions.addWidget(save_button)
                layout.addLayout(actions)

                self.output = QPlainTextEdit()
                self.output.setPlaceholderText(
                    "Generated license keys and validation results appear here."
                )
                layout.addWidget(self.output, 1)
                self.key_location = QLabel(
                    f"Signing key location: {self.private_path}"
                )
                self.key_location.setWordWrap(True)
                layout.addWidget(self.key_location)

                self.perpetual.toggled.connect(self.expiry.setDisabled)
                self.expiry.setDisabled(self.perpetual.isChecked())

            def generate(self):
                if not self.customer.text().strip() or not self.product.text().strip():
                    QMessageBox.warning(
                        self, "Missing information",
                        "Enter both a customer and product name."
                    )
                    return
                if not self.private_path.exists() or not self.public_path.exists():
                    QMessageBox.critical(
                        self, "Signing keys unavailable",
                        "The signing-key pair is incomplete. Restore it from backup."
                    )
                    return
                try:
                    private_key = load_private_key(self.private_path)
                    expiry = None if self.perpetual.isChecked() else self.expiry.date().toString("yyyy-MM-dd")
                    if expiry and date.fromisoformat(expiry) < date.today():
                        QMessageBox.warning(self, "Invalid expiration", "Choose today or a future date.")
                        return
                    self.generated = [
                        issue_license(
                            private_key,
                            self.customer.text().strip(),
                            self.product.text().strip(),
                            self.tier.currentText(),
                            expiry,
                            self.machine.text().strip() or None,
                        )
                        for _ in range(self.count.value())
                    ]
                    self.output.setPlainText("\n".join(self.generated))
                except (OSError, ValueError) as exc:
                    QMessageBox.critical(self, "Could not generate license", str(exc))

            def validate(self):
                token = self.output.toPlainText().strip().splitlines()
                if not token:
                    QMessageBox.information(self, "Validate license", "Paste a license key into the output area first.")
                    return
                try:
                    public_key = load_public_key(self.public_path)
                    valid, message, payload = validate_license(
                        token[0], public_key, self.product.text().strip() or None,
                        self.machine.text().strip() or None,
                    )
                    details = json.dumps(payload, indent=2) if payload else ""
                    self.output.setPlainText(
                        ("VALID: " if valid else "INVALID: ") + message
                        + ("\n" + details if details else "")
                    )
                except (OSError, ValueError) as exc:
                    QMessageBox.critical(self, "Could not validate license", str(exc))

            def export_csv(self):
                if not self.generated:
                    QMessageBox.information(self, "Export licenses", "Generate licenses before exporting.")
                    return
                path, _ = QFileDialog.getSaveFileName(
                    self, "Export licenses", "licenses.csv", "CSV files (*.csv)"
                )
                if not path:
                    return
                try:
                    with open(path, "w", newline="", encoding="utf-8") as stream:
                        writer = csv.writer(stream)
                        writer.writerow(["license_key"])
                        writer.writerows([[item] for item in self.generated])
                    QMessageBox.information(self, "Export complete", f"Saved {len(self.generated)} license(s).")
                except OSError as exc:
                    QMessageBox.critical(self, "Export failed", str(exc))

        return _Dialog()
