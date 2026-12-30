# Copyright (c) 2026, tfss and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

from metta.metta.doctype.patient_registration.patient_registration import (
	normalize_abha_address,
	normalize_abha_number,
)

# On IntegrationTestCase, the doctype test records and all
# link-field test record dependencies are recursively loaded
# Use these module variables to add/remove to/from that list
EXTRA_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]
IGNORE_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]


class IntegrationTestPatientRegistration(IntegrationTestCase):
	"""
	Integration tests for PatientRegistration.
	Use this class for testing interactions between multiple components.
	"""

	def test_abha_number_is_stored_hyphenated(self):
		for typed in ("91123456789012", "91-1234-5678-9012", " 91 1234 5678 9012 "):
			self.assertEqual(normalize_abha_number(typed), "91-1234-5678-9012")

	def test_abha_number_rejects_wrong_length(self):
		for bad in ("9112345678901", "911234567890123", "91-1234-5678-901X"):
			with self.assertRaises(frappe.ValidationError):
				normalize_abha_number(bad)

	def test_blank_abha_is_none(self):
		self.assertIsNone(normalize_abha_number("  "))
		self.assertIsNone(normalize_abha_address(""))

	def test_abha_address_lowercased_and_checked(self):
		self.assertEqual(normalize_abha_address(" Ravi.K@SBX "), "ravi.k@sbx")
		self.assertEqual(normalize_abha_address("ravi_k@abdm"), "ravi_k@abdm")
		for bad in ("ravi@gmail.com", "ravi", "@abdm", "ra@abdm"):
			with self.assertRaises(frappe.ValidationError):
				normalize_abha_address(bad)
