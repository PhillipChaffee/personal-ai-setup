"""Consume only the selected Terraform resume credential before starting children."""
import argparse
import os


def take(args: argparse.Namespace) -> None:
    together = os.environ.pop("TOGETHER_API_KEY", None)
    enrollment = os.environ.pop("TS_AUTHKEY", None)
    if args.action == "resume":
        if args.step == "together":
            args.together_api_key = together
        elif args.step == "enroll":
            args.ts_authkey = enrollment
