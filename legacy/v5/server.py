from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json, webbrowser
from threading import Timer
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, brier_score_loss
from xgboost import XGBClassifier
from lightgbm import LGBMClassifier

ROOT = Path(__file__).resolve().parent

def models():
    return {'Logística': make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
            'XGBoost': XGBClassifier(n_estimators=80,max_depth=3,learning_rate=.05,subsample=.85,colsample_bytree=.85,reg_lambda=5,n_jobs=1,random_state=42,eval_metric='logloss'),
            'LightGBM': LGBMClassifier(n_estimators=80,num_leaves=7,max_depth=3,learning_rate=.05,min_child_samples=25,reg_lambda=5,n_jobs=1,random_state=42,verbosity=-1)}

def predict(train_x, train_y, test_x):
    if len(np.unique(train_y)) < 2:
        raise ValueError('Treino sem duas classes; aumente a amostra.')
    out = {}
    for name, model in models().items():
        model.fit(train_x,train_y)
        out[name]=model.predict_proba(test_x)[:,1]
    out['Momentum']=(test_x[:,1]>0).astype(float)
    out['Frequência histórica']=np.full(len(test_x),train_y.mean())
    return out

def analyze(d):
    x=np.asarray(d['x'],dtype=float); r=np.asarray(d['returns'],dtype=float); latest=np.asarray(d['latest'],dtype=float).reshape(1,-1)
    if x.ndim!=2 or x.shape[1]!=7 or latest.shape!=(1,7) or len(x)!=len(r) or not 180<=len(x)<=100000 or not all(np.isfinite(z).all() for z in (x,r,latest)) or np.any(r<=-1): raise ValueError('Dados inválidos ou insuficientes (mínimo 180 exemplos).')
    y=(r>0).astype(int); th=float(d['threshold']); cost=float(d['cost']);
    if not .5<=th<1 or not 0<=cost<=.1: raise ValueError('Parâmetros inválidos.')
    result={'live':{k:float(v[0]) for k,v in predict(x,y,latest).items()},'n':len(x)}
    if d.get('evaluate'):
        start=len(x)//2; edges=np.linspace(start,len(x),6,dtype=int); preds={}
        for a,b in zip(edges[:-1],edges[1:]):
            for name,p in predict(x[:a-1],y[:a-1],x[a:b]).items(): preds.setdefault(name,[]).extend(p.tolist())
        metrics=[]
        trade_stats={}
        for name, vals in preds.items():
            p=np.array(vals); ret=r[start:]; truth=y[start:]; pos=p>=th; net=np.where(pos,ret-cost,0); eq=np.cumprod(1+net); peak=np.maximum.accumulate(np.r_[1.,eq])[1:];
            metrics.append(dict(model=name,auc=float(roc_auc_score(truth,p)) if len(np.unique(truth))==2 else None,brier=float(brier_score_loss(truth,p)),accuracy=float(np.mean((p>=.5)==truth)),trades=int(pos.sum()),return_net=float(eq[-1]-1),drawdown=float(np.min(eq/peak-1))))
            trade_ret=ret[pos]
            trade_net=net[pos]
            wins=trade_net[trade_net>0]
            losses=trade_net[trade_net<0]
            trade_stats[name]=dict(
                trades=int(pos.sum()),
                signal_rate=float(np.mean(pos)),
                win_rate=float(np.mean(trade_net>0)) if len(trade_net) else None,
                expected_gross_trade=float(np.mean(trade_ret)) if len(trade_ret) else None,
                expected_net_trade=float(np.mean(trade_net)) if len(trade_net) else None,
                avg_win_trade=float(np.mean(wins)) if len(wins) else None,
                avg_loss_trade=float(np.mean(losses)) if len(losses) else None,
                avg_up_move=float(np.mean(trade_ret[trade_ret>0])) if np.any(trade_ret>0) else None,
                avg_down_move=float(np.mean(trade_ret[trade_ret<=0])) if np.any(trade_ret<=0) else None,
            )
        best=max(metrics,key=lambda z:z['return_net'])['model'] if metrics else None
        result.update(metrics=metrics, trade_stats=trade_stats, best_model=best, test_n=len(x)-start)
    return result

class Handler(BaseHTTPRequestHandler):
    def send_json(self,obj,status=200):
        data=json.dumps(obj,allow_nan=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path!='/': self.send_error(404); return
        data=(ROOT/'index.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        if self.path!='/api/models': self.send_error(404); return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<30000000: raise ValueError('Tamanho inválido')
            self.send_json(analyze(json.loads(self.rfile.read(n))))
        except Exception as e: self.send_json({'error':str(e)},400)

if __name__=='__main__':
    url='http://127.0.0.1:8765'; print('Abra '+url+' — Ctrl+C encerra.'); server=ThreadingHTTPServer(('127.0.0.1',8765),Handler); Timer(.7,lambda:webbrowser.open(url)).start(); server.serve_forever()
