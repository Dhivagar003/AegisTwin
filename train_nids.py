"""Train and evaluate on a labeled NSL-KDD-style CSV. No packet capture."""
import argparse,json
from pathlib import Path

def fit(csv,target,output):
    import pandas as pd
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import classification_report,confusion_matrix
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder
    import joblib
    df=pd.read_csv(csv)
    if target not in df:
        raise ValueError('Use a labeled training CSV and set --target to its class column.')
    y=df.pop(target).astype(str).str.strip().str.lower()
    if set(y)!={'normal','anomaly'}:
        raise ValueError('Expected normal and anomaly labels.')
    df=df.drop(columns=['ip','host','src_ip','dst_ip','timestamp','id'],errors='ignore')
    cat=list(df.select_dtypes(exclude='number').columns)
    X,V,Y,W=train_test_split(df,y,test_size=.2,random_state=42,stratify=y)
    model=make_pipeline(ColumnTransformer([('category',OneHotEncoder(handle_unknown='ignore'),cat)],remainder='passthrough'),
          RandomForestClassifier(n_estimators=100,random_state=42,n_jobs=2,class_weight='balanced'))
    model.fit(X,Y)
    pred=model.predict(V)
    result=dict(train=len(X),holdout=len(V),columns=list(df.columns),
        labels=['normal','anomaly'],confusion=confusion_matrix(W,pred,labels=['normal','anomaly']).tolist(),
        report=classification_report(W,pred,output_dict=True,zero_division=0))
    output.mkdir(parents=True,exist_ok=True)
    joblib.dump(model,output/'nids.joblib')
    (output/'metrics.json').write_text(json.dumps(result,indent=2))
    return result

def append_result(path,host,ip,label,probability):
    """Call from your local prediction code, using real metadata for the same flow."""
    from engine import prediction
    d=dict(host=str(host),ip=str(ip),prediction=str(label),confidence=float(probability))
    prediction(d)
    with Path(path).open('a',encoding='utf-8') as f:
        f.write(json.dumps(d)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('csv',type=Path)
    p.add_argument('--target',default='class')
    p.add_argument('--output',type=Path,default=Path('model'))
    args=p.parse_args()
    print(json.dumps(fit(args.csv,args.target,args.output),indent=2))
