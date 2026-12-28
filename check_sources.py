"""Read-only local check. Does not save or print individual events."""
import sensors
print('Testing local collectors. No records will be saved.')
for name,factory in [('TCP',sensors.network)]+([('Windows Security',sensors.windows)] if sensors.WINDOWS else []):
    try:
        rows=next(factory())
        print(name,'OK |',len(rows),'records observed')
    except Exception as exc:
        print(name,'unavailable:',type(exc).__name__)
        if getattr(exc,'stderr',None):
            print(exc.stderr.decode('utf-8','replace')[:500])
