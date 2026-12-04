import itertools
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

PROJECT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_DIR / "backend_cloud_function"
for module_path in (PROJECT_DIR, BACKEND_DIR):
    if str(module_path) not in sys.path:
        sys.path.insert(0, str(module_path))

import config
import rules_engine
import sheets_api
import simulate_crm
import whatsapp_api


class FakeWorksheet:
    def __init__(self) -> None:
        self.rows = [
            [
                "Nom_Client",
                "Telephone",
                "Type_Message",
                "Message",
                "Statut",
                "Date_Envoi",
            ]
        ]
        self.col_count = 26

    def row_values(self, row_index: int) -> list[str]:
        return self.rows[row_index - 1].copy()

    def add_cols(self, count: int) -> None:
        self.col_count += count

    def update_cell(self, row_index: int, column_index: int, value: str) -> None:
        row = self.rows[row_index - 1]
        while len(row) < column_index:
            row.append("")
        row[column_index - 1] = value

    def append_row(self, values: list[str], value_input_option: str) -> None:
        self.last_value_input_option = value_input_option
        self.rows.append(values)

    def get_all_values(self) -> list[list[str]]:
        return self.rows

    def get_all_records(self) -> list[dict[str, str]]:
        if not self.rows:
            return []
        headers = self.rows[0]
        return [
            dict(zip(headers, row))
            for row in self.rows[1:]
        ]

    def clear(self) -> None:
        self.rows.clear()


class CloudConfigurationTests(unittest.TestCase):
    def test_get_secret_prefers_environment_then_uses_streamlit_secrets(self) -> None:
        streamlit_stub = SimpleNamespace(
            secrets={"CLOUD_ONLY_KEY": "from-cloud", "SHARED_KEY": "from-cloud"}
        )
        with (
            patch.object(config, "_ENV_PATH", Path("missing-local-env")),
            patch.dict("os.environ", {"SHARED_KEY": "from-env"}, clear=True),
            patch.dict(sys.modules, {"streamlit": streamlit_stub}),
        ):
            self.assertEqual(config.get_secret("SHARED_KEY"), "from-env")
            self.assertEqual(config.get_secret("CLOUD_ONLY_KEY"), "from-cloud")
            self.assertIsNone(config.get_secret("MISSING_KEY"))

    def test_google_credentials_fall_back_to_streamlit_service_account(self) -> None:
        service_account = {
            "type": "service_account",
            "client_email": "test@example.com",
            "private_key": "test-private-key",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
        worksheet = object()
        spreadsheet = SimpleNamespace(sheet1=worksheet)
        google_client = Mock()
        google_client.open_by_key.return_value = spreadsheet
        streamlit_stub = SimpleNamespace(
            secrets={"gcp_service_account": service_account}
        )
        credentials = object()

        with (
            patch.object(
                sheets_api,
                "_get_configuration",
                return_value=("sheet", Path("missing-service-account.json")),
            ),
            patch.object(
                sheets_api.Credentials,
                "from_service_account_info",
                return_value=credentials,
            ) as from_info,
            patch.object(sheets_api.gspread, "authorize", return_value=google_client),
            patch.dict(sys.modules, {"streamlit": streamlit_stub}),
        ):
            result = sheets_api.get_worksheet()

        self.assertIs(result, worksheet)
        from_info.assert_called_once_with(
            service_account, scopes=sheets_api._SCOPES
        )

    def test_add_client_creates_queue_row_in_existing_sheet_schema(self) -> None:
        worksheet = FakeWorksheet()
        with patch.object(sheets_api, "get_worksheet", return_value=worksheet):
            row_index = sheets_api.add_client(
                "Client",
                "212600000000",
                "video",
                "https://drive.google.com/media",
                "Message de contexte",
            )

        self.assertEqual(row_index, 2)
        self.assertEqual(worksheet.rows[0][-1], "Contexte")
        self.assertEqual(worksheet.rows[1][0:6], [
            "Client",
            "212600000000",
            "video",
            "https://drive.google.com/media",
            "À_Envoyer",
            "",
        ])
        self.assertEqual(worksheet.rows[1][-1], "Message de contexte")


class WhatsAppDriveTests(unittest.TestCase):
    def test_google_drive_urls_are_converted_and_other_urls_preserved(self) -> None:
        self.assertEqual(
            whatsapp_api.convert_google_drive_url(
                "https://drive.google.com/file/d/abc_123-X/view?usp=sharing"
            ),
            "https://drive.usercontent.google.com/download?id=abc_123-X"
            "&export=download&confirm=t",
        )
        url = "https://example.com/media.pdf"
        self.assertEqual(whatsapp_api.convert_google_drive_url(url), url)

    def test_drive_download_uses_direct_file_url(self) -> None:
        download_response = Mock(
            content=b"pdf-data",
            headers={"Content-Type": "application/pdf"},
        )
        upload_response = Mock(status_code=200)
        upload_response.json.return_value = {"id": "media-id"}
        with (
            patch.object(whatsapp_api.requests, "get", return_value=download_response) as get,
            patch.object(whatsapp_api.requests, "post", return_value=upload_response),
        ):
            whatsapp_api._upload_media_to_meta(
                "https://drive.google.com/file/d/file-123/view?usp=sharing",
                "pdf",
                "token",
                "phone-id",
            )

        get.assert_called_once_with(
            "https://drive.usercontent.google.com/download?id=file-123"
            "&export=download&confirm=t",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )

    def test_drive_html_response_is_rejected_before_meta_upload(self) -> None:
        html_responses = [
            (b"<!DOCTYPE html><html></html>", "application/octet-stream"),
            (b"<html></html>", "application/octet-stream"),
            (b"not-html-bytes", "text/html; charset=UTF-8"),
        ]
        for content, content_type in html_responses:
            with self.subTest(content_type=content_type, content=content[:12]):
                download_response = Mock(
                    content=content,
                    headers={"Content-Type": content_type},
                )
                with (
                    patch.object(
                        whatsapp_api.requests, "get", return_value=download_response
                    ),
                    patch.object(whatsapp_api.requests, "post") as post,
                    self.assertRaisesRegex(
                        RuntimeError,
                        "Google Drive a renvoyé une page HTML au lieu du fichier",
                    ),
                ):
                    whatsapp_api._upload_media_to_meta(
                        "https://drive.google.com/file/d/file-123/view",
                        "video",
                        "token",
                        "phone-id",
                    )

                post.assert_not_called()

    def test_meta_media_upload_uses_fixed_mime_types_and_filenames(self) -> None:
        download_response = Mock(
            content=b"media-bytes",
            headers={"Content-Type": "application/octet-stream"},
        )
        upload_response = Mock(status_code=200)
        upload_response.json.return_value = {"id": "media-id"}
        expected = {
            "video": ("video.mp4", "video/mp4"),
            "image": ("image.jpg", "image/jpeg"),
            "pdf": ("Document_Commercial.pdf", "application/pdf"),
            "document": ("Document_Commercial.pdf", "application/pdf"),
        }

        for media_type, (filename, mime_type) in expected.items():
            with self.subTest(media_type=media_type):
                with (
                    patch.object(
                        whatsapp_api.requests,
                        "get",
                        return_value=download_response,
                    ),
                    patch.object(
                        whatsapp_api.requests,
                        "post",
                        return_value=upload_response,
                    ) as post,
                ):
                    whatsapp_api._upload_media_to_meta(
                        "https://example.com/media",
                        media_type,
                        "token",
                        "phone-id",
                    )

                self.assertEqual(post.call_args.kwargs["data"]["type"], mime_type)
                self.assertEqual(
                    post.call_args.kwargs["files"]["file"],
                    (filename, b"media-bytes", mime_type),
                )

    def test_meta_upload_error_includes_full_response_text(self) -> None:
        download_response = Mock(
            content=b"pdf-bytes",
            headers={"Content-Type": "application/pdf"},
        )
        upload_response = Mock(
            ok=False,
            status_code=400,
            text='{"error":{"message":"Unsupported file type","code":131053}}',
        )
        with (
            patch.object(whatsapp_api.requests, "get", return_value=download_response),
            patch.object(whatsapp_api.requests, "post", return_value=upload_response),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Unsupported file type.*131053",
            ):
                whatsapp_api._upload_media_to_meta(
                    "https://example.com/document.pdf",
                    "pdf",
                    "token",
                    "phone-id",
                )

    def test_document_payload_uses_fixed_commercial_filename(self) -> None:
        response = Mock(ok=True)
        response.json.return_value = {"messages": [{"id": "wamid.test"}]}
        with (
            patch.object(
                whatsapp_api,
                "_get_credentials",
                return_value=("token", "phone-id"),
            ),
            patch.object(
                whatsapp_api,
                "_upload_media_to_meta",
                return_value="media-id",
            ),
            patch.object(whatsapp_api.requests, "post", return_value=response) as post,
        ):
            result = whatsapp_api.send_media_message(
                "212600000000", "document", "drive-url"
            )

        self.assertTrue(result["success"])
        self.assertEqual(
            post.call_args.kwargs["json"]["document"]["filename"],
            "Document_Commercial.pdf",
        )


class TargetedSendTests(unittest.TestCase):
    def test_immediate_send_processes_only_the_new_row(self) -> None:
        clients = [
            {
                "Statut": "À_Envoyer",
                "Message": "first",
                "Telephone": "212600000001",
                "row_index": 2,
            },
            {
                "Statut": "À_Envoyer",
                "Message": "second",
                "Telephone": "212600000002",
                "row_index": 3,
            },
        ]
        with (
            patch.object(rules_engine, "get_all_clients", return_value=clients),
            patch.object(
                rules_engine,
                "build_personalized_payload",
                side_effect=lambda *args: (args[2], ""),
            ),
            patch.object(
                rules_engine,
                "send_media_message",
                return_value={"success": True, "response": {}},
            ) as send_message,
            patch.object(rules_engine, "update_client"),
            patch.object(rules_engine.time, "sleep"),
        ):
            stats = rules_engine.process_all_clients(only_row_index=3)

        self.assertEqual(stats["envoyes"], 1)
        self.assertEqual(send_message.call_args.args[0], "212600000002")
        self.assertEqual(send_message.call_count, 1)


class CrmSimulationTests(unittest.TestCase):
    def test_reset_starts_with_first_drive_media_and_correct_type(self) -> None:
        worksheet = FakeWorksheet()
        with (
            patch.object(simulate_crm, "get_worksheet", return_value=worksheet),
            patch.object(
                simulate_crm,
                "get_secret",
                side_effect=lambda key: {
                    "DEMO_PHONE_1": "212600000001",
                    "DEMO_PHONE_2": "212600000002",
                }.get(key),
            ),
        ):
            simulate_crm.reset_demo_sheet()

        self.assertEqual(worksheet.rows[1][2:4], list(simulate_crm.DEMO_MEDIA[0]))
        self.assertEqual(worksheet.rows[1][4], "À_Envoyer")
        self.assertEqual(worksheet.rows[1][1], "212600000001")

    def test_phone_normalization_and_reset_cycle_alternate_demo_numbers(self) -> None:
        worksheet = FakeWorksheet()
        demo_phones = ["+212 600 000 001", "212 600 000 002"]
        with (
            patch.object(simulate_crm, "get_worksheet", return_value=worksheet),
            patch.object(simulate_crm, "get_all_clients", return_value=[]),
            patch.object(simulate_crm, "process_all_clients"),
        ):
            simulate_crm.reset_demo_sheet(demo_phones=demo_phones)
            simulate_crm.simulate_crm_cycle(
                send_messages=False,
                demo_phones=demo_phones,
            )
            simulate_crm.simulate_crm_cycle(
                send_messages=False,
                demo_phones=demo_phones,
            )

        self.assertEqual(simulate_crm.normalize_phone(" +212 600 000 001 "), "212600000001")
        self.assertEqual(
            [row[1] for row in worksheet.rows[1:]],
            ["212600000001", "212600000002", "212600000001"],
        )

    def test_reset_restarts_phone_rotation_at_primary_number(self) -> None:
        worksheet = FakeWorksheet()
        demo_phones = ["212600000001", "212600000002"]
        with (
            patch.object(simulate_crm, "get_worksheet", return_value=worksheet),
            patch.object(simulate_crm, "get_all_clients", return_value=[]),
            patch.object(simulate_crm, "process_all_clients"),
        ):
            simulate_crm.reset_demo_sheet(demo_phones=demo_phones)
            simulate_crm.simulate_crm_cycle(
                send_messages=False,
                demo_phones=demo_phones,
            )
            simulate_crm.reset_demo_sheet(demo_phones=demo_phones)

        self.assertEqual(worksheet.rows[1][1], "212600000001")

    def test_reset_falls_back_to_first_phone_in_existing_sheet(self) -> None:
        worksheet = FakeWorksheet()
        worksheet.append_row(
            ["Sara", "+212 600 000 003", "link", "https://example.com", "Déjà_Envoyé", ""],
            value_input_option="RAW",
        )
        with (
            patch.object(simulate_crm, "get_worksheet", return_value=worksheet),
            patch.object(simulate_crm, "get_secret", return_value=None),
        ):
            simulate_crm.reset_demo_sheet()

        self.assertEqual(worksheet.rows[1][1], "212600000003")

    def test_simulation_cycles_through_all_demo_media(self) -> None:
        worksheet = FakeWorksheet()
        appended_row_indices = []
        with (
            patch.object(simulate_crm, "get_worksheet", return_value=worksheet),
            patch.object(simulate_crm, "get_all_clients", return_value=[]),
            patch.object(simulate_crm, "process_all_clients") as process_all_clients,
            patch.object(
                simulate_crm,
                "_MEDIA_CYCLE",
                itertools.cycle(simulate_crm.DEMO_MEDIA),
            ),
        ):
            for _ in range(len(simulate_crm.DEMO_MEDIA)):
                row_index = simulate_crm.simulate_crm_cycle(
                    send_messages=False,
                    demo_phones=["212600000001", "212600000002"],
                )
                self.assertIsInstance(row_index, int)
                appended_row_indices.append(row_index)

        self.assertEqual(
            [row[2:4] for row in worksheet.rows[1:]],
            [list(media) for media in simulate_crm.DEMO_MEDIA],
        )
        self.assertEqual(appended_row_indices, list(range(2, 2 + len(simulate_crm.DEMO_MEDIA))))
        process_all_clients.assert_not_called()


class LinkMessageTests(unittest.TestCase):
    def test_link_message_includes_custom_text_and_preview_without_media_upload(self) -> None:
        response = Mock(ok=True)
        response.json.return_value = {"messages": [{"id": "wamid.link"}]}
        with (
            patch.object(
                whatsapp_api,
                "_get_credentials",
                return_value=("token", "phone-id"),
            ),
            patch.object(whatsapp_api, "convert_google_drive_url") as convert,
            patch.object(whatsapp_api.requests, "post", return_value=response) as post,
        ):
            result = whatsapp_api.send_link_message(
                "212600000001",
                "Bonjour Sara, voici le catalogue.",
                "https://issuu.com/categories/business",
            )

        payload = post.call_args.kwargs["json"]
        self.assertTrue(result["success"])
        self.assertEqual(payload["type"], "text")
        self.assertTrue(payload["text"]["preview_url"])
        self.assertEqual(
            payload["text"]["body"],
            "Bonjour Sara, voici le catalogue.\nhttps://issuu.com/categories/business",
        )
        convert.assert_not_called()

    def test_rules_engine_routes_all_link_type_aliases_to_link_sender(self) -> None:
        for media_type in ("link", "lien", "url"):
            client = {
                "Statut": "À_Envoyer",
                "Message": "https://www.hubspot.com/products/crm",
                "Telephone": "212600000001",
                "Type_Message": media_type,
                "Nom_Client": "Sara",
                "Contexte": "Voici le catalogue CRM.",
                "row_index": 2,
            }
            with self.subTest(media_type=media_type):
                with (
                    patch.object(rules_engine, "get_all_clients", return_value=[client]),
                    patch.object(
                        rules_engine,
                        "build_personalized_payload",
                        return_value=("Bonjour Sara, voici le catalogue CRM.", ""),
                    ) as build_payload,
                    patch.object(
                        rules_engine,
                        "send_link_message",
                        return_value={"success": True, "response": {}},
                    ) as send_link,
                    patch.object(rules_engine, "send_media_message") as send_media,
                    patch.object(rules_engine, "update_client"),
                    patch.object(rules_engine.time, "sleep"),
                ):
                    stats = rules_engine.process_all_clients()

                self.assertEqual(stats["envoyes"], 1)
                self.assertEqual(
                    build_payload.call_args.args,
                    ("Sara", "texte", "Voici le catalogue CRM."),
                )
                self.assertEqual(
                    send_link.call_args.args,
                    (
                        "212600000001",
                        "Bonjour Sara, voici le catalogue CRM.",
                        "https://www.hubspot.com/products/crm",
                    ),
                )
                send_media.assert_not_called()


if __name__ == "__main__":
    unittest.main()
