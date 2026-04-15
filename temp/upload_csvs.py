"""Upload run 13.csv and schedules_run-14.csv to Manual Checker."""
import urllib.request, urllib.error, json, uuid, os, sys

BASE_URL = "http://localhost/api"


def login():
    data = json.dumps({"username": "admin1", "password": "12345"}).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/auth/login",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    resp = urllib.request.urlopen(req)
    return json.loads(resp.read())["access_token"]


def upload_file(filepath, academic_year, semester, token):
    filename = os.path.basename(filepath)
    boundary = uuid.uuid4().hex

    with open(filepath, "rb") as f:
        file_data = f.read()

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode() + file_data + (
        f"\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="academic_year"\r\n\r\n'
        f"{academic_year}"
        f"\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="semester"\r\n\r\n'
        f"{semester}"
        f"\r\n--{boundary}--\r\n"
    ).encode()

    req = urllib.request.Request(
        f"{BASE_URL}/manual-upload/upload",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    try:
        resp = urllib.request.urlopen(req, timeout=300)
        result = json.loads(resp.read())
        print(
            f"  upload_id        = {result.get('upload_id')}\n"
            f"  total_violations = {result.get('total_violations')}\n"
            f"  total_penalty    = {result.get('total_penalty_points')}\n"
            f"  completeness     = {result.get('completeness_score')}"
        )
        return result
    except urllib.error.HTTPError as e:
        body_text = e.read().decode()[:800]
        print(f"  FAILED: HTTP {e.code}\n  {body_text}")
        return None


def main():
    token = login()
    print("Authenticated.\n")

    base = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "Manual Checker Data",
    )

    print(f"=== Uploading run 13.csv ===")
    upload_file(os.path.join(base, "run 13.csv"), 2025, 1, token)

    print(f"\n=== Uploading schedules_run-14.csv ===")
    upload_file(os.path.join(base, "schedules_run-14.csv"), 2025, 1, token)


if __name__ == "__main__":
    main()
