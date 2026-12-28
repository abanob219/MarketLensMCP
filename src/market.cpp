#include "market.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <tuple>
#include <utility>
namespace ml {
namespace {
constexpr double trading_days=252.;
constexpr size_t max_rows=20000;
bool leap(int y){return y%4==0&&(y%100!=0||y%400==0);}
bool date_ok(const std::string& s) {
    if(s.size()!=10||s[4]!='-'||s[7]!='-') return false;
    for(size_t i=0;i<s.size();++i) if(i!=4&&i!=7&&(s[i]<'0'||s[i]>'9')) return false;
    int y=std::stoi(s.substr(0,4)),m=std::stoi(s.substr(5,2)),d=std::stoi(s.substr(8,2));
    static constexpr int days[]={0,31,28,31,30,31,30,31,31,30,31,30,31};
    return y>=1900&&y<=2200&&m>=1&&m<=12&&d>=1&&d<=days[m]+(m==2&&leap(y));
}
void require(bool ok,const char* msg){if(!ok) throw std::invalid_argument(msg);}
double mean(const std::vector<double>& r){return std::accumulate(r.begin(),r.end(),0.)/r.size();}
double stdev(const std::vector<double>& r){if(r.size()<2)return 0.;double m=mean(r),v=0;for(double x:r)v+=(x-m)*(x-m);return std::sqrt(v/(r.size()-1));}
std::vector<double> returns(const Series& s){std::vector<double> r;for(size_t i=1;i<s.size();++i)r.push_back(s[i].close/s[i-1].close-1.);return r;}
std::ostringstream out(){std::ostringstream s;s<<std::setprecision(10);return s;}
std::string header(const Series& s,const std::string& label){auto o=out();o<<"\"dataset\":"<<json_string(label)<<",\"first_date\":"<<json_string(s.front().date)<<",\"last_date\":"<<json_string(s.back().date)<<",\"observations\":"<<s.size();return o.str();}
double maxdd(const std::vector<double>& prices){double peak=prices.front(),dd=0;for(auto p:prices){peak=std::max(peak,p);dd=std::min(dd,p/peak-1);}return dd;}
double average_tail(const Series& s,size_t n){n=std::min(s.size(),n);double a=0;for(size_t i=s.size()-n;i<s.size();++i)a+=s[i].close;return a/n;}
std::vector<double> tail(const std::vector<double>& r,size_t end,size_t n){return {r.begin()+static_cast<long>(end-n),r.begin()+static_cast<long>(end)};}
// Only returns through t-1 are observed when forecasting return t.
using Features=std::array<double,4>;
Features features(const std::vector<double>& r,size_t t){auto five=tail(r,t,5);return {r[t-1],mean(five),mean(tail(r,t,20)),stdev(five)};}
using Mat=std::array<std::array<double,5>,5>;
using Vec=std::array<double,5>;
Vec solve(Mat a,Vec b){
    for(size_t i=0;i<5;++i){
        size_t p=i;for(size_t j=i+1;j<5;++j)if(std::abs(a[j][i])>std::abs(a[p][i]))p=j;
        if(std::abs(a[p][i])<1e-12)throw std::runtime_error("singular ridge system");
        std::swap(a[p],a[i]);std::swap(b[p],b[i]);double d=a[i][i];
        for(size_t k=i;k<5;++k) a[i][k]/=d;
        b[i]/=d;
        for(size_t j=0;j<5;++j)if(j!=i){double u=a[j][i];for(size_t k=i;k<5;++k)a[j][k]-=u*a[i][k];b[j]-=u*b[i];}
    }return b;
}
double train_predict(const std::vector<double>& r,size_t t,size_t window,double reg){
    const size_t start=t-window;
    std::vector<Features> X; X.reserve(window);
    Features m{},sd{};
    for(size_t i=start;i<t;++i){X.push_back(features(r,i));for(size_t k=0;k<4;++k)m[k]+=X.back()[k]/window;}
    for(auto row:X)for(size_t k=0;k<4;++k)sd[k]+=(row[k]-m[k])*(row[k]-m[k])/window;
    for(double& x:sd)x=std::max(std::sqrt(x),1e-9);
    Mat A{};Vec b{};
    for(size_t i=0;i<X.size();++i){Vec x{1};for(size_t k=0;k<4;++k)x[k+1]=(X[i][k]-m[k])/sd[k];for(size_t j=0;j<5;++j){b[j]+=x[j]*r[start+i];for(size_t k=0;k<5;++k)A[j][k]+=x[j]*x[k];}}
    for(size_t j=1;j<5;++j) A[j][j]+=reg;
    Vec beta=solve(A,b); auto row=features(r,t);double pred=beta[0];
    for(size_t k=0;k<4;++k) pred+=beta[k+1]*(row[k]-m[k])/sd[k];
    return pred;
}
struct Metric{double ae=0,se=0;unsigned n=0,dir=0;void add(double y,double p){ae+=std::abs(y-p);se+=(y-p)*(y-p);dir+=(p>0)==(y>0);++n;}std::string json()const{auto f=out();f<<"{\"mae\":"<<ae/n<<",\"rmse\":"<<std::sqrt(se/n)<<",\"direction_accuracy\":"<<static_cast<double>(dir)/n<<"}";return f.str();}};
}
std::string json_string(const std::string& text){
    std::ostringstream s;s<<'"';for(unsigned char c:text){switch(c){case '"':s<<"\\\"";break;case '\\':s<<"\\\\";break;case '\n':s<<"\\n";break;case '\r':s<<"\\r";break;case '\t':s<<"\\t";break;default:if(c<32){s<<"\\u00"<<std::hex<<std::setw(2)<<std::setfill('0')<<static_cast<int>(c)<<std::dec;}else s<<c;}}s<<'"';return s.str();
}
Series load_csv(const std::string& file){
    std::ifstream f(file,std::ios::binary);if(!f)throw std::invalid_argument("CSV cannot be opened");
    f.seekg(0,std::ios::end);require(f.tellg()>=0&&f.tellg()<=4*1024*1024,"CSV exceeds 4 MiB");f.seekg(0);
    std::string line;require(static_cast<bool>(std::getline(f,line)),"CSV empty");if(!line.empty()&&line.back()=='\r')line.pop_back();
    require(line=="date,close","expected CSV header date,close");Series s;
    while(std::getline(f,line)){if(!line.empty()&&line.back()=='\r')line.pop_back();require(line.size()<=64,"CSV row too long");auto p=line.find(',');require(p!=std::string::npos&&line.find(',',p+1)==std::string::npos,"expected two CSV fields");auto date=line.substr(0,p),value=line.substr(p+1);require(date_ok(date),"invalid calendar date");require(s.empty()||date>s.back().date,"dates must be increasing and unique");
        size_t used=0;double close=0;try{close=std::stod(value,&used);}catch(...){throw std::invalid_argument("invalid close");}
        require(used==value.size()&&std::isfinite(close)&&close>=0.01&&close<=1e7,"close outside allowed finite range [0.01,1e7]");s.push_back({date,close});require(s.size()<=max_rows,"CSV has too many observations");
    }require(s.size()>=2,"need at least two prices");return s;
}
std::string info(const Series& s,const std::string& label){
    auto r=returns(s);std::vector<double> prices;for(auto p:s)prices.push_back(p.close);auto o=out();
    o<<"{"<<header(s,label)<<",\"last_close\":"<<s.back().close<<",\"total_return\":"<<s.back().close/s.front().close-1<<",\"mean_daily_return\":"<<mean(r)<<",\"annualized_volatility\":"<<stdev(r)*std::sqrt(trading_days)<<",\"max_drawdown\":"<<maxdd(prices)<<",\"moving_average_20\":"<<average_tail(s,20)<<",\"moving_average_50\":"<<average_tail(s,50)<<",\"series\":[";
    const size_t n=std::min<size_t>(s.size(),500);for(size_t i=s.size()-n;i<s.size();++i){if(i!=s.size()-n)o<<',';o<<"{\"date\":"<<json_string(s[i].date)<<",\"close\":"<<s[i].close<<"}";}o<<"]}";return o.str();
}
std::string correlation(const Series& a,const Series& b,const std::string& al,const std::string& bl){
    // Align prices first, then compute synchronized interval returns; mismatched lengths cannot coerce dates.
    size_t i=0,j=0;std::vector<std::pair<double,double>> pairs;
    while(i<a.size()&&j<b.size()){if(a[i].date<b[j].date)++i;else if(b[j].date<a[i].date)++j;else{pairs.emplace_back(a[i].close,b[j].close);++i;++j;}}
    require(pairs.size()>=4,"need at least four common dates");std::vector<double>x,y;
    for(size_t k=1;k<pairs.size();++k){x.push_back(pairs[k].first/pairs[k-1].first-1);y.push_back(pairs[k].second/pairs[k-1].second-1);}
    double mx=mean(x),my=mean(y),xx=0,yy=0,xy=0;for(size_t k=0;k<x.size();++k){double dx=x[k]-mx,dy=y[k]-my;xx+=dx*dx;yy+=dy*dy;xy+=dx*dy;}
    auto o=out();o<<"{\"dataset_a\":"<<json_string(al)<<",\"dataset_b\":"<<json_string(bl)<<",\"common_dates\":"<<pairs.size()<<",\"aligned_returns\":"<<x.size()<<",\"pearson\":";
    if(xx==0||yy==0)o<<"null";else o<<std::clamp(xy/std::sqrt(xx*yy),-1.,1.);o<<"}";return o.str();
}
std::string forecast(const Series& s,const std::string& label,unsigned train,double lambda){
    require(train>=30&&train<=500,"training window must be 30..500");require(std::isfinite(lambda)&&lambda>=1e-6&&lambda<=1000,"lambda must be 1e-6..1000");
    auto r=returns(s);require(r.size()>=20+train+10,"not enough observations for walk-forward evaluation");
    // At most the latest 500 held-out observations. Fixed window re-fit every step.
    size_t first=std::max<size_t>(20+train,r.size()>500?r.size()-500:0);
    Metric model,zero,previous;auto o=out();o<<"{"<<header(s,label)<<",\"training_window\":"<<train<<",\"ridge_lambda\":"<<lambda<<",\"eval_count\":"<<r.size()-first<<",\"predictions\":[";
    for(size_t t=first;t<r.size();++t){double p=train_predict(r,t,train,lambda);model.add(r[t],p);zero.add(r[t],0.);previous.add(r[t],r[t-1]);if(t!=first)o<<',';o<<"{\"date\":"<<json_string(s[t+1].date)<<",\"actual_return\":"<<r[t]<<",\"predicted_return\":"<<p<<",\"previous_return\":"<<r[t-1]<<"}";}
    o<<"],\"metrics\":{\"ridge\":"<<model.json()<<",\"zero_return\":"<<zero.json()<<",\"previous_return\":"<<previous.json()<<"},\"next_return_estimate\":"<<train_predict(r,r.size(),train,lambda)<<",\"note\":\"Exploratory walk-forward estimate, not a trading signal or confidence interval.\"}";return o.str();
}
std::string stress(const Series& s,const std::string& label,double shock,unsigned horizon){
    require(std::isfinite(shock)&&shock>=-.95&&shock<=1.,"shock must be within [-0.95,1]");require(horizon>=1&&horizon<=60,"horizon must be 1..60");std::vector<double> log_returns;for(size_t i=1;i<s.size();++i)log_returns.push_back(std::log(s[i].close/s[i-1].close));double v=stdev(log_returns),p=s.back().close,post=p*(1+shock);auto o=out();
    o<<"{"<<header(s,label)<<",\"shock\":"<<shock<<",\"horizon_observations\":"<<horizon<<",\"starting_close\":"<<p<<",\"shock_close\":"<<post<<",\"low_path_terminal\":"<<post*std::exp(-v*std::sqrt(horizon))<<",\"flat_path_terminal\":"<<post<<",\"high_path_terminal\":"<<post*std::exp(v*std::sqrt(horizon))<<",\"note\":\"Deterministic shock plus illustrative log-volatility-scaled paths; not a probability or VaR.\"}";return o.str();
}
}
