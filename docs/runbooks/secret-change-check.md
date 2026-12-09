# Secret checks for code and test evidence

GitHub push protection remains enabled. The GitHub Actions check adds a second
layer for commits on main and pull requests targeting main, including changes
to XML, JSON, and other text-based test evidence. It is not a pre-publication
control by itself: GitHub already has the branch when CI starts. It does not
scan the entire history or automatically remove old material.

To scan before any network push, install the checksum-verified Gitleaks v8.30.1
binary from the official release and add it to PATH. In this clone only:

    git config --local --get core.hooksPath

If a custom hook directory or an active pre-push hook from another tool exists,
keep it and chain this repository's hook into it instead. Otherwise:

    git config --local core.hooksPath .githooks

Fetch the target remote's main branch before the first push of a new branch.
The hook scans introduced commits, including intermediate commits, and fails
closed if the scanner or base is missing. A secret in any intermediate commit
must be removed from that local commit before pushing; adding a later cleanup
commit does not make the earlier commit safe to publish.

Do not publish raw JUnit XML, verbose test captures, or environment dumps
without a scan. Prefer sanitized evidence that does not include request
headers, credentials, or credential-like test inputs. To avoid echoing a
possible credential in diagnostics, the scan prints only the outcome.
Check the local commit range privately if blocked; revoke any real exposed
credential through its provider. Do not paste findings into a public PR.
