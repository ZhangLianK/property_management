from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, create_autospec, patch

import frappe

from property_management.patches import rename_property_project


class TestRenamePropertyProject(TestCase):
	def setUp(self):
		self.frappe = SimpleNamespace(
			db=Mock(),
			conf=frappe._dict(developer_mode=1),
			flags=frappe._dict(in_patch=False),
			rename_doc=create_autospec(frappe.rename_doc),
			ValidationError=frappe.ValidationError,
		)
		self.frappe.db.get_value.return_value = "Property"
		self.frappe.db.exists.return_value = False
		patcher = patch.object(rename_property_project, "frappe", self.frappe)
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_app_owned_project_uses_standard_rename_in_patch_mode(self):
		def rename(*args, **kwargs):
			self.assertEqual(self.frappe.conf.developer_mode, 0)
			self.assertTrue(self.frappe.flags.in_patch)

		self.frappe.rename_doc.side_effect = rename
		rename_property_project.execute()
		self.frappe.db.get_value.assert_called_once_with("DocType", "Project", "module")
		self.frappe.rename_doc.assert_called_once_with(
			"DocType", "Project", "Property Project",
			force=True, show_alert=False, rebuild_search=False,
		)
		self.assertEqual(self.frappe.conf.developer_mode, 1)
		self.assertFalse(self.frappe.flags.in_patch)

	def test_fresh_install_without_legacy_project_is_skipped(self):
		self.frappe.db.get_value.return_value = None
		rename_property_project.execute()
		self.frappe.db.exists.assert_not_called()
		self.frappe.rename_doc.assert_not_called()

	def test_erpnext_project_is_never_renamed(self):
		self.frappe.db.get_value.return_value = "Projects"
		rename_property_project.execute()
		self.frappe.db.exists.assert_not_called()
		self.frappe.rename_doc.assert_not_called()

	def test_existing_target_is_rejected_without_changing_runtime_flags(self):
		self.frappe.db.exists.return_value = True
		with self.assertRaisesRegex(frappe.ValidationError, "同时存在"):
			rename_property_project.execute()
		self.frappe.rename_doc.assert_not_called()
		self.assertEqual(self.frappe.conf.developer_mode, 1)
		self.assertFalse(self.frappe.flags.in_patch)

	def test_flags_are_restored_after_rename_failure(self):
		error = RuntimeError("Rename failed")
		self.frappe.rename_doc.side_effect = error
		with self.assertRaises(RuntimeError) as caught:
			rename_property_project.execute()
		self.assertIs(caught.exception, error)
		self.assertEqual(self.frappe.conf.developer_mode, 1)
		self.assertFalse(self.frappe.flags.in_patch)

	def test_original_runtime_values_are_preserved(self):
		for developer_mode in (None, 0, 1):
			for in_patch in (None, False, True):
				with self.subTest(developer_mode=developer_mode, in_patch=in_patch):
					self.frappe.conf.developer_mode = developer_mode
					self.frappe.flags.in_patch = in_patch
					rename_property_project.execute()
					self.assertEqual(self.frappe.conf.developer_mode, developer_mode)
					self.assertIs(self.frappe.flags.in_patch, in_patch)

	def test_repeated_execution_after_success_does_not_rename_again(self):
		rename_property_project.execute()
		self.frappe.db.get_value.return_value = None
		rename_property_project.execute()
		self.assertEqual(self.frappe.rename_doc.call_count, 1)
