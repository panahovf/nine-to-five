# Does Statistics Canada have data that the page doesn't have yet?
#
# Asks Statistics Canada's Web Data Service for the newest data point of every Statistics Canada series in series.csv,
# with the time it was released: the same kind of request as step 1 (getDataFromVectorsAndLatestNPeriods, by vector),
# for one data point each instead of the whole history. It compares the newest of those release times with
# "data_released" in site/data/labour.json, the newest release the page was built from (step 2 writes it). If Statistics
# Canada's is later, there is new data. It prints the answer and, on GitHub Actions, passes "new=true" or "new=false" to
# the next steps.
#
# Before 8:30 on a release day, Statistics Canada locks the tables due that day and answers "The product is not released
# yet": that counts as nothing new yet, and a later run asks again. Any other trouble (the request is refused, there is no
# answer after three tries, or the answer isn't what we expect) stops with an error, so the run fails and GitHub emails
# the repository's owner, instead of passing for "nothing new".
#
#   python tools/check_new_data.py
import csv
import json
import os
import sys
import time

import requests

WDS = "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods"
HERE = os.path.dirname(os.path.abspath(__file__))


def answer_is(new):
    """Pass the answer to the next steps on GitHub Actions ("new=true" or "new=false")."""
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"new={'true' if new else 'false'}\n")


# the page's Statistics Canada series: vector number -> table, e.g. 2062815 -> "14-10-0287-01"
with open(os.path.join(HERE, "..", "series.csv"), encoding="utf-8") as f:
    table_of = {int(row["vector"]): row["table"] for row in csv.DictReader(f) if row["source"] == "statcan"}
request = [{"vectorId": vector, "latestN": 1} for vector in table_of]

# ask; no answer at all (a timeout, the network) or a server error is tried again, up to three times
for attempt in range(1, 4):
    try:
        r = requests.post(WDS, json=request, timeout=90)
    except requests.RequestException as error:
        print(f"No answer from Statistics Canada (try {attempt} of 3): {error}")
        if attempt == 3:
            sys.exit("Statistics Canada could not be reached.")
        time.sleep(20)
        continue
    try:
        answer = r.json()
    except ValueError:              # not JSON, e.g. an error page
        answer = None
    # a table with a release due today is locked until 8:30: nothing new yet
    if isinstance(answer, dict) and "not released yet" in str(answer.get("message", "")).lower():
        print("A release is due today and isn't out yet (Statistics Canada publishes at 8:30, Ottawa time).")
        answer_is(False)
        sys.exit(0)
    if r.status_code >= 500 and attempt < 3:
        print(f"Statistics Canada answered with error {r.status_code} (try {attempt} of 3).")
        time.sleep(20)
        continue
    if r.status_code != 200 or not isinstance(answer, list):
        sys.exit(f"Statistics Canada refused the request or sent something unexpected (HTTP {r.status_code}): "
                 f"{r.text[:200]!r}")
    break

# the release time of each series' newest data point (Ottawa time, e.g. "2026-11-26T08:30")
released = {}
for entry in answer:
    points = entry.get("object", {}).get("vectorDataPoint") if entry.get("status") == "SUCCESS" else None
    if points:
        released[entry["object"]["vectorId"]] = points[0]["releaseTime"]
    else:
        print("Statistics Canada could not return:", entry)
if not released:
    sys.exit("Statistics Canada sent no data points.")
theirs = max(released.values())

# the newest release the page was built from (missing in a page built before this check existed: then rebuild)
with open(os.path.join(HERE, "..", "site", "data", "labour.json"), encoding="utf-8") as f:
    ours = json.load(f).get("data_released")

new = ours is None or theirs > ours
print(f"Newest release at Statistics Canada: {theirs.replace('T', ' ')}. Newest in the page: "
      f"{ours.replace('T', ' ') if ours else 'not recorded'}.")
if new:
    tables = sorted({table_of[v] for v, t in released.items() if ours is None or t > ours})
    print("New data in:", ", ".join(tables))
else:
    print("Nothing new.")
answer_is(new)
