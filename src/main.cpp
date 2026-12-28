#include "market.hpp"
#include <iostream>
#include <cmath>
#include <stdexcept>
#include <string>
namespace {
double number(const char* v){size_t n=0;double x=std::stod(v,&n);if(n!=std::string(v).size()||!std::isfinite(x))throw std::invalid_argument("invalid numeric option");return x;}
unsigned positive(const char* v){double x=number(v);if(x<1||x>10000||x!=std::floor(x))throw std::invalid_argument("expected positive integer");return static_cast<unsigned>(x);}
}
int main(int argc,char** argv){
    try {
        if(argc<4)throw std::invalid_argument("usage: marketlens summary CSV LABEL | forecast CSV LABEL [WINDOW LAMBDA] | stress CSV LABEL SHOCK HORIZON | correlation CSV_A LABEL_A CSV_B LABEL_B");
        std::string cmd=argv[1],label=argv[3];
        if(label.empty()||label.size()>80)throw std::invalid_argument("label must be 1..80 characters");
        auto x=ml::load_csv(argv[2]);
        if(cmd=="summary"&&argc==4)std::cout<<ml::info(x,label);
        else if(cmd=="forecast"&&(argc==4||argc==6))std::cout<<ml::forecast(x,label,argc==6?positive(argv[4]):60,argc==6?number(argv[5]):.1);
        else if(cmd=="stress"&&argc==6)std::cout<<ml::stress(x,label,number(argv[4]),positive(argv[5]));
        else if(cmd=="correlation"&&argc==6){if(std::string(argv[5]).size()>80)throw std::invalid_argument("label too long");std::cout<<ml::correlation(x,ml::load_csv(argv[4]),label,argv[5]);}
        else throw std::invalid_argument("unknown command or incorrect argument count");
        std::cout<<'\n';return 0;
    }catch(const std::exception& e){std::cerr<<"marketlens: "<<e.what()<<"\n";return 2;}
}
