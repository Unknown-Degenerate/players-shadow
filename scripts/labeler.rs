// Nearest-centroid classifiers. Each input row is one class byte followed by
// 48x27 luminance bytes and 32 optional key indicators. No external crates.
use std::{env,fs,io::{self,Read,Write}};
const D:usize=48*27+32;
const C:usize=9;
const MAGIC:&[u8]=b"SHDW2";

fn features(row:&[u8])->Vec<f32>{
    row.iter().enumerate().map(|(i,&v)|{
        if i>=D-32 {v as f32/128.0} else {(v as f32/255.0).sqrt()}
    }).collect()
}

fn fit(data:&[u8],mode:u8)->Vec<u8>{
    assert!(!data.is_empty() && data.len()%(D+1)==0);
    let mut sums=vec![vec![0f32;D];C];
    let mut norms=[0f64;C];
    let mut counts=[0u32;C];
    for row in data.chunks_exact(D+1){
        let k=row[0] as usize;
        assert!(k<if mode==0 {C} else {7});
        counts[k]+=1;
        for (s,v) in sums[k].iter_mut().zip(features(&row[1..])){*s+=v;norms[k]+=(v*v) as f64;}
    }
    assert!(counts.iter().filter(|&&n| n>0).count()>=2);
    let mut out=MAGIC.to_vec();
    out.push(mode);
    for (i,sum) in sums.iter().enumerate(){
        out.extend(counts[i].to_le_bytes());
        let mut spread=norms[i]/counts[i].max(1) as f64;
        for s in sum {
            let mean=s/counts[i].max(1) as f32;
            spread-=(mean*mean) as f64;
            out.extend(mean.to_le_bytes());
        }
        out.extend((spread.max(0.) as f32).to_le_bytes());
    }
    out
}

fn predict(model:&[u8],row:&[u8],mode:u8)->(usize,f32,bool,u32){
    assert_eq!(model.len(),6+C*(D+2)*4);
    assert_eq!(&model[..5],MAGIC);
    assert_eq!(model[5],mode);
    assert_eq!(row.len(),D);
    let x=features(row);
    let mut scores=Vec::new();
    for (i,block) in model[6..].chunks_exact(4*(D+2)).enumerate(){
        if block[..4]==[0;4]{continue;}
        let d:f32=block[4..].chunks_exact(4).zip(&x).map(|(b,v)|{
            let diff=f32::from_le_bytes(b.try_into().unwrap())-v;
            diff*diff
        }).sum();
        assert!(d.is_finite());
        scores.push((d,i));
    }
    scores.sort_by(|a,b|a.0.total_cmp(&b.0));
    let margin=(scores[1].0-scores[0].0)/scores[1].0.max(1e-8);
    let best=scores[0].1;
    let offset=6+best*4*(D+2);
    let count=u32::from_le_bytes(model[offset..offset+4].try_into().unwrap());
    let end=offset+4*(D+2);
    let spread=f32::from_le_bytes(model[end-4..end].try_into().unwrap());
    (best,margin,scores[0].0>2.25*spread.max(0.0001),count)
}

fn main(){
    let a:Vec<_>=env::args().collect();
    let mode=match a[2].as_str() {"screen"=>0,"intent"=>1,_=>panic!("unknown task")};
    let mut data=Vec::new();
    io::stdin().read_to_end(&mut data).unwrap();
    match a[1].as_str(){
        "train"=>io::stdout().write_all(&fit(&data,mode)).unwrap(),
        "predict"=>{
            let model=fs::read(&a[3]).unwrap();
            assert_eq!(data.len()%D,0);
            for row in data.chunks_exact(D){
                let (k,m,far,n)=predict(&model,row,mode);
                println!("{} {:.5} {} {}",k,m,far,n);
            }
        },
        _=>panic!("unknown command")
    }
}

#[test]
fn multiclass(){
    for task in [0,1]{
        let mut rows=Vec::new();
        for i in 0..7{rows.push(i);rows.extend(vec![i*30;D]);}
        let model=fit(&rows,task);
        for i in 0..7{assert_eq!(predict(&model,&vec![i*30;D],task).0,i as usize);}
    }
}
