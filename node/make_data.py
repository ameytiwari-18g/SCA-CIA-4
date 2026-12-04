import csv, random, datetime as dt
random.seed(42)
refs = {"Jamnagar-A":(180,"West"),"Vadinar-A":(60,"West"),"Mumbai-A":(40,"West"),"Kochi-A":(45,"South"),
        "Mangaluru-A":(45,"South"),"Vizag-A":(40,"East"),"Paradip-A":(45,"East"),"Panipat-A":(45,"North")}  # kt/day, simulated sites
sup = [ # supplier, country, route, grade, price premium USD/bbl, freight USD/bbl, lead days, on_time %, quality reject %, risk 0-100, capacity kt per order
 ["SUP01","Iraq","Hormuz","Medium sour",-1.5,2.1,9,86,1.8,70,400],
 ["SUP02","Saudi Arabia","Hormuz","Medium sour",1.2,2.0,8,93,0.6,65,450],
 ["SUP03","UAE","Fujairah bypass","Light sour",1.8,1.9,7,92,0.7,40,200],
 ["SUP04","Russia","Suez/Red Sea","Medium sour",-4.0,4.8,28,81,1.5,60,500],
 ["SUP05","USA","Cape","Light sweet",2.5,5.2,42,90,0.5,20,300],
 ["SUP06","Nigeria","Cape","Light sweet",2.0,3.6,24,84,1.2,35,250],
 ["SUP07","Brazil","Cape","Medium sweet",0.8,4.1,32,88,0.9,18,220],
 ["SUP08","Kuwait","Hormuz","Medium sour",0.3,2.0,9,91,0.8,68,250]]
with open("suppliers.csv","w",newline="") as f:
    w=csv.writer(f); w.writerow("supplier_id,country,route,grade,premium_usd_bbl,freight_usd_bbl,lead_time_days,on_time_pct,quality_reject_pct,geo_risk_score,max_kt_per_order".split(",")); w.writerows(sup)
cols="record_id,date,refinery,region,supplier_id,route,throughput_kt,receipts_kt,closing_inventory_kt,storage_capacity_kt,days_of_cover,safety_stock_days,reorder_point_kt,in_transit_kt,lead_time_days,delay_days,brent_usd_bbl,landed_cost_usd_bbl,freight_usd_bbl,on_time_flag".split(",")
rows=[]; n=0; start=dt.date(2024,12,3); price=[]; p=78.0
for d in range(731):
    day=start+dt.timedelta(d); target=75 if d<450 else 112
    p+=0.04*(target-p)+random.gauss(0,1.3); price.append(round(p,2))
for name,(cap,reg) in refs.items():
    inv=cap*18.0
    for d in range(731):
        day=start+dt.timedelta(d); s=random.choice(sup)
        thr=cap*random.uniform(.9,1.05)
        cover=inv/cap
        rec=max(0,random.gauss(cap*(1+0.12*(17-cover)/5),cap*.35))
        if d>690 and name in ("Mumbai-A","Kochi-A","Paradip-A"): rec*=0.78
        inv=min(max(inv+rec-thr,cap*4),cap*28)
        delay=0 if random.random()*100<s[7] else random.randint(1,7)
        n+=1
        rows.append([f"R{n:05d}",day.isoformat(),name,reg,s[0],s[2],round(thr,1),round(rec,1),round(inv,1),cap*28,round(inv/cap,2),12,cap*(12+4),round(cap*random.uniform(2,9),1),s[6],delay,price[d],round(price[d]+s[4]+s[5],2),s[5],int(delay==0)])
with open("crude_operations.csv","w",newline="") as f:
    w=csv.writer(f); w.writerow(cols); w.writerows(rows)
print(len(rows))
