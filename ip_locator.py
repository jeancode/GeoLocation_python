#!/usr/bin/env python3
'''
GeoLocationIp - Advanced IP Geolocation Tool
============================================
Consults ip-api.com to retrieve geographic information for one or more IPs.
Supports single IP, batch file, and multiple output formats (table, JSON, CSV).

Usage:
    python ip_locator.py 8.8.8.8
    python ip_locator.py 8.8.8.8 --output json
    python ip_locator.py --batch ips.txt --output csv
'''

import argparse
import ipaddress
import json
import sys
import csv
import io
import urllib.request
import urllib.error
from typing import Optional, Dict, Any, List

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
API_URL_TEMPLATE = "https://ip-api.com/json/{}"
REQUEST_TIMEOUT = 15  # seconds
USER_AGENT = "GeoLocationIp/2.0"
FIELDS = [
    ("country",      "Country"),
    ("countryCode",  "CC"),
    ("regionName",   "Region"),
    ("region",       "RegionCode"),
    ("city",         "City"),
    ("zip",          "ZIP"),
    ("lat",          "Latitude"),
    ("lon",          "Longitude"),
    ("timezone",     "Timezone"),
    ("isp",          "ISP"),
    ("org",          "Organization"),
    ("as",           "AS"),
    ("query",        "IP"),
]
FIELD_KEYS = [f[0] for f in FIELDS]
FIELD_LABELS = [f[1] for f in FIELDS]

# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------

def validate_ip(ip: str) -> str:
    '''Validate and normalize an IP address (IPv4 or IPv6).

    Raises ValueError if the IP is private / not globally routable
    (unless it is a loopback / unspecified test address).
    '''
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        raise ValueError(f"Invalid IP format: '{ip}'")

    # Warn about private / non-routable, but allow them anyway for testing
    if addr.is_private:
        print(f"[WARNING] {ip} is a private address. Geolocation data may be empty.",
              file=sys.stderr)
    return str(addr)


def query_ip(ip: str, timeout: int = REQUEST_TIMEOUT) -> Dict[str, Any]:
    '''Query the ip-api.com service for a single IP.

    Returns the parsed JSON dictionary.
    Raises RuntimeError on API failure, URLError on network issues.
    '''
    url = API_URL_TEMPLATE.format(ip)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    with urllib.request.urlopen(req, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))

    if data.get("status") == "fail":
        raise RuntimeError(f"API error for {ip}: {data.get('message', 'unknown')}")

    return data


def query_multiple(ips: list, timeout: int = REQUEST_TIMEOUT) -> list:
    '''Query multiple IPs sequentially.  ip-api.com free tier allows
    ~45 req/min, so we keep it sequential.
    '''
    results = []
    for ip in ips:
        try:
            results.append(query_ip(ip, timeout))
        except Exception as exc:
            # Keep partial failures as dict with error info
            results.append({
                "query": ip,
                "status": "fail",
                "message": str(exc),
            })
    return results


# ---------------------------------------------------------------------------
# Output formatters
# ---------------------------------------------------------------------------

def format_table(results: list) -> str:
    '''Format results as a human-readable text table.'''
    lines = []
    sep = '-' * 65
    for data in results:
        if data.get("status") == "fail":
            lines.append(f"  [!] {data.get('query', '??')}  =>  ERROR: {data.get('message')}")
            continue

        ip = data.get("query", "?")
        lines.append(sep)
        lines.append(f"  Geolocation for {ip}")
        lines.append(sep)
        lines.append(f"  {'Country:':<16s} {data.get('country', '-')} ({data.get('countryCode', '-')})")
        lines.append(f"  {'Region:':<16s} {data.get('regionName', '-')} ({data.get('region', '-')})")
        lines.append(f"  {'City:':<16s} {data.get('city', '-')}")
        lines.append(f"  {'ZIP:':<16s} {data.get('zip', '-')}")
        lines.append(f"  {'Latitude:':<16s} {data.get('lat', '-')}")
        lines.append(f"  {'Longitude:':<16s} {data.get('lon', '-')}")
        lines.append(f"  {'Timezone:':<16s} {data.get('timezone', '-')}")
        lines.append(f"  {'ISP:':<16s} {data.get('isp', '-')}")
        lines.append(f"  {'Organization:':<16s} {data.get('org', '-')}")
        lines.append(f"  {'AS:':<16s} {data.get('as', '-')}")
        lines.append("")

    lines.append(sep)
    lines.append("NOTE: IP geolocation uses public ISP databases, not GPS triangulation.")
    lines.append("Precision is usually limited to city / ISP datacenter level.")
    return "\n".join(lines)


def format_json(results: list) -> str:
    '''Pretty-print results as JSON.'''
    return json.dumps(results, indent=2, ensure_ascii=False)


def format_csv(results: list) -> str:
    '''Return CSV string with all fields.'''
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELD_KEYS, extrasaction="ignore")
    writer.writeheader()
    for r in results:
        # Only write successful rows
        if r.get("status") != "fail":
            writer.writerow(r)
        else:
            writer.writerow({"query": r.get("query", "??"),
                             "country": f"ERROR: {r.get('message', '')}"})
    return buf.getvalue()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="GeoLocationIp - IP geolocation tool using ip-api.com",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python ip_locator.py 8.8.8.8
  python ip_locator.py 8.8.8.8 --output json
  python ip_locator.py 1.1.1.1 8.8.8.8
  python ip_locator.py --batch ips.txt --output csv > report.csv
        """,
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "ips", nargs="*", default=[],
        help="One or more IP addresses to look up (e.g. 8.8.8.8 1.1.1.1)",
    )
    group.add_argument(
        "-b", "--batch", metavar="FILE",
        help="Text file with one IP per line",
    )

    parser.add_argument(
        "-o", "--output", choices=["table", "json", "csv"],
        default="table",
        help="Output format (default: table)",
    )
    parser.add_argument(
        "-t", "--timeout", type=int, default=REQUEST_TIMEOUT,
        help=f"Request timeout in seconds (default: {REQUEST_TIMEOUT})",
    )
    parser.add_argument(
        "--no-warnings", action="store_true",
        help="Suppress warnings (e.g. private IP notice)",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    # Collect IPs
    ip_list = []

    if args.batch:
        try:
            with open(args.batch, "r", encoding="utf-8") as fh:
                ip_list = [line.strip() for line in fh
                           if line.strip() and not line.strip().startswith("#")]
        except FileNotFoundError:
            print(f"Error: file not found -> {args.batch}", file=sys.stderr)
            sys.exit(1)
        except OSError as exc:
            print(f"Error reading file: {exc}", file=sys.stderr)
            sys.exit(1)
    else:
        ip_list = args.ips

    if not ip_list:
        parser.print_help(sys.stderr)
        sys.exit(1)

    # Validate IPs
    valid_ips = []
    for raw_ip in ip_list:
        try:
            valid_ips.append(validate_ip(raw_ip))
        except ValueError as exc:
            if not args.no_warnings:
                print(f"[WARNING] Skipping: {exc}", file=sys.stderr)

    if not valid_ips:
        print("Error: no valid IPs to query.", file=sys.stderr)
        sys.exit(1)

    # Query
    results = query_multiple(valid_ips, timeout=args.timeout)

    # Format & print
    formatters = {
        "table": format_table,
        "json":  format_json,
        "csv":   format_csv,
    }
    output = formatters[args.output](results)
    print(output)


if __name__ == "__main__":
    main()
