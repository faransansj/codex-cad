import runpy
ns=runpy.run_path('model.py')
obj=ns.get('result')
print(len(getattr(obj, 'solids', lambda: [])()))
