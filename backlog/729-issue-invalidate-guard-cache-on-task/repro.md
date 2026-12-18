1. 1. Scan a safe task store and obtain a cached guard report.
2. 2. Add or remove a duplicate state folder without changing Git refs.
3. 3. Run guard scan again and observe the stale duplicate finding.
4. 4. Run guard rebuild and observe the finding disappear, proving filesystem state was omitted from cache freshness.